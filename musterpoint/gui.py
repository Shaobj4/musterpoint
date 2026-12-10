"""The Musterpoint window."""

import json
import os
import re
import shlex
import subprocess
import time
from datetime import date as dt_date

from .core import *          # noqa: F401,F403
from .core import (_input_box_empty, _screen, _wait, _lines, _prompt_text)  # noqa: F401

# ---- the window -----------------------------------------------------------------------
#
# Layout (every divider can be dragged; positions, size and sort are remembered):
#
#   ┌ header bar: Open · Phone on/off · Move · Bin ········ search · Pause & reboot · ☰ ┐
#   │ banner: "N sessions not reopened yet  [Reopen them all]"                         │
#   │ ┌ list of sessions ───────────────────────┬ details of the selected one ───────┐ │
#   │ │ ● Session title                         │ Title                             │ │
#   │ │   first words you typed (dim)           │ [open] [📱 on phone]               │ │
#   │ └─────────────────────────────────────────┴───────────────────────────────────┘ │
#   │ activity log (drag the divider down to hide it)                                   │
#   └───────────────────────────────────────────────────────────────────────────────────┘
#
# Keys: F11 full screen · Ctrl+F search · Enter open/show · Delete → Bin ·
#       Ctrl+R refresh · Ctrl+Q quit · Esc leaves search / full screen

import threading                              # noqa: E402
import gi                                     # noqa: E402
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gtk, Gdk, GLib, Pango, GdkPixbuf, PangoCairo    # noqa: E402
from . import (activity, agents, claims, config, context, family, handover, mic, nextmsg, pickup, retire,   # noqa: E402
               todo)
from .badges import badge                      # noqa: E402
from . import help as helptext                 # noqa: E402
from . import prompts                          # noqa: E402
from .core import _pane as core_pane           # noqa: E402
from .themes import THEMES, SYSTEM, theme_css      # noqa: E402

# store columns
(C_ID, C_SEL, C_TITLE, C_DIR, C_WHEN, C_SIZE, C_STATUS, C_MTIME, C_BYTES,
 C_TITLE_MK, C_STATUS_MK, C_ICON) = range(12)
UI = os.path.join(STATE, "ui.json")      # sort, window size, divider positions

CSS = b"""
.sb-perm { border: 2px solid #e3b341; border-radius: 8px; padding: 8px; margin-top: 4px; }
.sb-textbox { border: 1px solid rgba(128,128,128,0.55); border-radius: 6px; }
.sb-load { font-size: small; padding: 2px 8px; }
.sb-load.sb-hot, .sb-load.sb-hot label { color: #f85149; font-weight: bold; }
.sb-title      { font-size: 15pt; font-weight: 800; }
.sb-dim        { opacity: 0.65; }
.sb-key        { opacity: 0.55; font-size: 9pt; font-weight: bold; }
.sb-pill       { border-radius: 999px; padding: 2px 10px; font-weight: bold; font-size: 9pt; }
.sb-open       { background-color: alpha(#3fb950, 0.18); color: #56d364; }
.sb-phone      { background-color: alpha(#a371f7, 0.22); color: #c9a8ff; }
.sb-closed     { background-color: alpha(currentColor, 0.10); }
.sb-warn       { background-color: alpha(#d29922, 0.20); color: #e3b341; }
.sb-side       { background-color: alpha(currentColor, 0.035); }
.sb-prompt     { background-color: alpha(currentColor, 0.06); border-radius: 8px; padding: 8px; }
.sb-log, .sb-log text { font-family: monospace; font-size: 9pt; }
.sb-reboot     { font-weight: bold; }
.sb-seg button { background-color: alpha(currentColor, 0.06); border: none; }
.sb-seg button:checked { background-color: alpha(#a371f7, 0.55); font-weight: bold; }
.sb-reply      { border-radius: 10px; border: 1px solid alpha(currentColor, 0.28); }
.sb-menurow    { padding: 8px 10px; border-radius: 9px; border: none; }
.sb-menurow:hover, .sb-tile:hover { background-color: alpha(currentColor, 0.10); }
.sb-tile       { padding: 12px 8px; border-radius: 12px; border: none; min-width: 84px;
                 background-color: alpha(currentColor, 0.06); }
.sb-actions    { background-color: alpha(currentColor, 0.05); border-radius: 12px; padding: 6px; }
.sb-nav row    { padding: 6px 10px; border-radius: 8px; margin: 1px 6px; }
.sb-nav        { background-color: transparent; }
.sb-navhead    { opacity: 0.5; font-size: 8pt; font-weight: bold; margin: 12px 16px 4px 16px; }
.sb-count      { opacity: 0.6; font-size: 9pt; }
.sb-card       { background-color: alpha(currentColor, 0.05); border-radius: 10px; padding: 12px;
                 margin: 6px 14px; }
.sb-hands      { background-color: alpha(currentColor, 0.06); border-bottom: 1px solid alpha(currentColor, 0.15); }
.sb-needsnow   { border-left: 4px solid #e3b341; }
.sb-summary    { background-color: alpha(#a371f7, 0.07); border: 1px solid alpha(#a371f7, 0.28);
                 border-radius: 10px; padding: 12px; }
"""

GREEN, PURPLE, AMBER = "#56d364", "#c9a8ff", "#e3b341"
RED = "#f85149"                          # readable on light and dark themes

# Layout density: list row padding, gap between details items, and spacing CSS.
DENSITY = {
    "compact": {"ypad": 2, "gap": 5, "css": """
.sb-nav row  { padding: 2px 8px; margin: 0 4px; }
.sb-card     { padding: 6px 8px; margin: 3px 10px; }
.sb-summary  { padding: 8px; }
.sb-prompt   { padding: 5px; }
.sb-navhead  { margin: 6px 12px 2px 12px; }
"""},
    "comfortable": {"ypad": 7, "gap": 10, "css": ""},
    "spacious": {"ypad": 7, "gap": 10, "css": ""},      # "Detailed": a third line per session
}


def _text_sort(col):
    """Sort text ignoring capitals, so 'apple' sits with 'Avocado'."""
    def cmp(model, a, b, _d):
        x, y = (model[a][col] or "").casefold(), (model[b][col] or "").casefold()
        return (x > y) - (x < y)
    return cmp


class Gauge(Gtk.DrawingArea):
    """A round gauge with a 10-minute line under it: the level at a glance."""

    def __init__(self, title, bands=(60, 85)):
        super().__init__()
        self.title, self.pct, self.big, self.sub, self.hist, self.bands = title, None, "…", "", [], bands
        self.set_size_request(106, 182)
        self.connect("draw", self.on_draw)

    def set(self, pct, big, sub="", hist=()):
        self.pct, self.big, self.sub, self.hist = pct, big, sub, list(hist)
        self.queue_draw()

    def level_colour(self, pct):
        hexcol = GREEN if pct is None or pct < self.bands[0] else AMBER if pct < self.bands[1] else RED
        h = hexcol.lstrip("#")
        return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))

    def _text(self, cr, text, size, bold, x, y, alpha=1.0, fg=None, width=None):
        lay = PangoCairo.create_layout(cr)
        fd = Pango.FontDescription.from_string("Sans " + ("Bold " if bold else "") + f"{size}")
        lay.set_font_description(fd)
        lay.set_text(text, -1)
        if width:
            lay.set_width(int(width * Pango.SCALE))
            lay.set_ellipsize(Pango.EllipsizeMode.END)
            lay.set_alignment(Pango.Alignment.CENTER)
        w, h = lay.get_pixel_size()
        cr.set_source_rgba(fg.red, fg.green, fg.blue, alpha)
        cr.move_to(x - (width / 2 if width else w / 2), y - h / 2)
        PangoCairo.show_layout(cr, lay)

    def on_draw(self, w, cr):
        import math
        W, H = w.get_allocated_width(), w.get_allocated_height()
        fg = w.get_style_context().get_color(w.get_state_flags())
        cx, cy, r = W / 2, 80, 42
        self._text(cr, self.title.upper(), 8, True, cx, 14, 0.6, fg, W - 12)
        cr.new_path()                                 # (the text leaves a pen position behind)
        cr.set_line_width(10)
        cr.set_line_cap(1)                            # round ends
        a0, a1 = 0.75 * math.pi, 2.25 * math.pi
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.13)
        cr.arc(cx, cy, r, a0, a1)
        cr.stroke()
        if self.pct is not None:
            col = self.level_colour(self.pct)
            cr.set_source_rgb(*col)
            cr.new_path()
            cr.arc(cx, cy, r, a0, a0 + (a1 - a0) * max(0.0, min(1.0, self.pct / 100)))
            cr.stroke()
        self._text(cr, self.big, 14, True, cx, cy - 3, 1.0, fg, 2 * r - 8)
        if self.sub:                                  # in the gap at the bottom of the ring, full width
            self._text(cr, self.sub, 8, False, cx, cy + 40, 0.7, fg, W - 14)
        cr.new_path()
        pts = [p for p in self.hist if p is not None][-120:]
        if len(pts) > 1:                              # the last 10 minutes
            x0, x1, y0, y1 = 14, W - 14, H - 8, H - 34
            cr.set_line_width(1.6)
            cr.set_source_rgba(*self.level_colour(max(pts[-12:])), 0.9)
            for i, v in enumerate(pts):
                x = x0 + (x1 - x0) * i / (len(pts) - 1)
                y = y0 + (y1 - y0) * max(0.0, min(100.0, v)) / 100
                (cr.move_to if i == 0 else cr.line_to)(x, y)
            cr.stroke()
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.12)
            cr.set_line_width(1)
            cr.move_to(x0, y0)
            cr.line_to(x1, y0)
            cr.stroke()


class WrapBox(Gtk.FlowBox):
    """A row that wraps onto more lines when there isn't room, used like a Gtk.Box."""

    def __init__(self, **kw):
        super().__init__(selection_mode=Gtk.SelectionMode.NONE, homogeneous=False,
                         column_spacing=6, row_spacing=6, max_children_per_line=12, **kw)

    def pack_start(self, w, *_a):
        self.add(w)
        w.get_parent().set_can_focus(False)          # the button inside takes the focus

    def reorder_child(self, child, pos):
        w = child.get_child() if isinstance(child, Gtk.FlowBoxChild) else child
        holder = w.get_parent()
        holder.remove(w)
        self.remove(holder)
        self.insert(w, pos)
        w.get_parent().set_can_focus(False)


def _esc(t):
    return GLib.markup_escape_text(t or "")


def _load_ui():
    try:
        with open(UI) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


class Sessions(Gtk.Window):

    def __init__(self, view=None):
        super().__init__(title="Musterpoint")
        self._start_view = view
        self.sessions, self.live, self.by_id = [], {}, {}
        self.needs_note = ""                         # what the last button on Needs you did
        self.drafts = {}                             # half-typed answers, kept across redraws
        self.todo_open = set()                       # Answers inbox groups left open
        self.ui = _load_ui()
        self.fullscreened = False
        self._sum_want, self._sum_timer, self._sum_running = None, None, False

        self._prov = None
        self.theme = None
        self._cells = []
        self.density = self.ui.get("density", "comfortable")
        if self.density not in DENSITY:
            self.density = "comfortable"
        self.scale_pct = 100
        dpi = Gtk.Settings.get_default().get_property("gtk-xft-dpi")
        self._base_dpi = dpi if dpi and dpi > 0 else 96 * 1024
        self.apply_theme(self.ui.get("theme", SYSTEM), refresh=False)
        self.set_scale(int(self.ui.get("scale", 100)), save=False)

        self.set_default_size(self.ui.get("w", 1280), self.ui.get("h", 780))
        if self.ui.get("max"):
            self.maximize()
        self.connect("window-state-event", self.on_state)

        self.build_header()

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(root)

        # search bar (Ctrl+F or the magnifier)
        self.search = Gtk.SearchEntry(placeholder_text="Search every conversation…")
        self.search.set_width_chars(50)
        self.search.connect("search-changed", lambda *_: self.on_search())
        self.hits = None                  # {session id: (matches, snippet)} while searching inside
        self.inside = Gtk.CheckButton(label="Inside conversations")
        self.inside.set_tooltip_text("Search everything you and Claude wrote, not just titles")
        self.inside.set_active(True)
        self.inside.connect("toggled", lambda *_: self.on_search())
        self.gist = Gtk.ToggleButton(label="Describe it")
        self.gist.set_tooltip_text("Write what you remember in your own words, then press Enter: your "
                                   "local model widens it into the words such a conversation would contain")
        self.gist.connect("toggled", lambda b: self.on_gist_mode())
        self.search.connect("activate", lambda *_: self.gist.get_active() and self.run_gist())
        self.gist_ai = Gtk.CheckButton(label="Search model")
        self.gist_ai.set_tooltip_text("Ticked: a small model finds conversations that MEAN the same as your "
                                      "description, whatever words they used (uses the processor for a moment). "
                                      "Not ticked: your local model suggests words to look for.")
        self.gist_ai.set_active(self.ui.get("gist_ai", True))
        self.gist_ai.set_no_show_all(True)
        self.gist_ai.connect("toggled", lambda b: (self.ui.__setitem__("gist_ai", b.get_active()), self.save_ui(),
                                                   self.hits and self.gist.get_active() and self.run_gist()))
        self.index_lbl = Gtk.Label()
        self.index_lbl.get_style_context().add_class("sb-dim")
        self.index_lbl.set_line_wrap(True)
        self.index_lbl.set_max_width_chars(60)
        sbox = Gtk.Box(spacing=12)
        sbox.pack_start(self.search, True, True, 0)
        sbox.pack_start(self.gist, False, False, 0)
        sbox.pack_start(self.gist_ai, False, False, 0)
        sbox.pack_start(self.inside, False, False, 0)
        sbox.pack_start(self.index_lbl, False, False, 0)
        self.searchbar = Gtk.SearchBar()
        self.searchbar.add(sbox)
        self.searchbar.connect_entry(self.search)
        self.searchbar.set_show_close_button(True)
        self.search_btn.bind_property("active", self.searchbar, "search-mode-enabled",
                                      gi.repository.GObject.BindingFlags.BIDIRECTIONAL)
        root.pack_start(self.searchbar, False, False, 0)

        # "These were open before the reboot" banner
        self.banner = Gtk.InfoBar(message_type=Gtk.MessageType.INFO)
        self.banner_lbl = Gtk.Label(xalign=0)
        self.banner_lbl.set_line_wrap(True)
        self.banner.get_content_area().add(self.banner_lbl)
        self.banner.add_button("Reopen them all", 1)
        self.banner.add_button("Dismiss", 2)
        self.banner.connect("response", self.on_banner)
        self.banner.set_no_show_all(True)
        root.pack_start(self.banner, False, False, 0)
        # every handover under way, and how the last ones ended
        self.hand_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.hand_box.get_style_context().add_class("sb-hands")
        self.hand_box.set_no_show_all(True)
        self.hand_done, self._hand_sig = [], None
        root.pack_start(self.hand_box, False, False, 0)

        # list | details, above the activity log — all draggable
        self.vpane = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        self.hpane = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.vpane.pack1(self.hpane, True, False)
        self.vpane.pack2(self.build_log(), False, True)
        self.hpane.pack1(self.build_left(), True, False)
        self.hpane.pack2(self.build_details(), False, False)   # never narrower than its contents
        root.pack_start(self.vpane, True, True, 0)
        self._side_set = False
        self.hpane.connect("size-allocate", self.on_hpane_alloc)
        # The log keeps its own height (measured from the bottom), so a bigger or
        # full-screen window gives the extra room to the list, not the log.
        self._log_set = False
        self.vpane.connect("size-allocate", self.on_vpane_alloc)

        self.connect("key-press-event", self.on_window_key)
        self.connect("delete-event", self.on_quit)
        self.connect("destroy", Gtk.main_quit)

        for bad in config.PROBLEM:
            GLib.idle_add(self.say, f"⚠ Your settings file ({short_dir(config.CONFIG_FILE)}): {bad}")
        gone = purge_old()
        if gone:
            self.say(f"Bin: {gone} session(s) older than {BIN_DAYS} days deleted for good.")
        self.header.set_subtitle("Reading your conversations…")
        self.reload()
        GLib.timeout_add_seconds(5, self.tick)

    def apply_theme(self, name, refresh=True):
        """Repaint Musterpoint in one of the built-in themes, or follow the desktop."""
        global GREEN, PURPLE, AMBER, RED
        screen = Gdk.Screen.get_default()
        if self._prov:
            Gtk.StyleContext.remove_provider_for_screen(screen, self._prov)
        t = THEMES.get(name)
        self.theme = t
        css = CSS
        if t:
            new = (t["green"], t["purple"], t["amber"])
        elif self._light_theme():
            # Colours picked for dark themes are faint on light ones: use deeper shades.
            new = ("#1a7f37", "#6f42c1", "#9a6700")
        else:
            new = ("#56d364", "#c9a8ff", "#e3b341")
        for old, n in zip((b"#56d364", b"#c9a8ff", b"#e3b341"), new):
            css = css.replace(old, n.encode())
        GREEN, PURPLE, AMBER = new
        RED = t["red"] if t else "#f85149"
        if t:
            css = css.replace(b"#a371f7", t["accent"].encode())   # cards follow the theme
            css += theme_css(t).encode()
        css += DENSITY[getattr(self, "density", "comfortable")]["css"].encode()
        self._prov = Gtk.CssProvider()
        self._prov.load_from_data(css)
        Gtk.StyleContext.add_provider_for_screen(screen, self._prov,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        if refresh and self.sessions:
            self.loaded(self.sessions)                  # re-colour status words
            self._nav_sig = None
            self.rebuild_nav()

    # ---- appearance: theme, density, size --------------------------------------------

    def set_theme(self, name):
        self.apply_theme(name)
        self.ui["theme"] = name
        self.save_ui()

    def set_density(self, key):
        if key not in DENSITY or key == self.density:
            return
        self.density = key
        self.name_size_col()
        d = DENSITY[key]
        for c in self._cells:
            c.set_property("ypad", d["ypad"])
        if hasattr(self, "d_box"):
            self.d_box.set_spacing(d["gap"])
        self.apply_theme(self.ui.get("theme", SYSTEM))      # re-applies spacing CSS + rows
        for row in self.store:
            if row[C_ID] in self.by_id:
                row[C_SIZE] = self.size_markup(self.by_id[row[C_ID]])
        self.view.columns_autosize()
        self.save_ui()

    def set_scale(self, pct, save=True):
        """Text (and everything sized by it) at pct% of normal, for this app only."""
        pct = max(70, min(150, int(pct)))
        if pct == self.scale_pct and save:
            return
        self.scale_pct = pct
        Gtk.Settings.get_default().set_property("gtk-xft-dpi", int(self._base_dpi * pct / 100))
        dlg = getattr(self, "_appearance", None)
        if dlg is not None and int(dlg.scale.get_value()) != pct:
            dlg.scale.set_value(pct)
        if save:
            self.save_ui()
            self.say(f"🔍 size: {pct}%")

    def on_cpu_model(self, b):
        bad = set_own_device("cpu" if b.get_active() else "gpu")
        if bad:
            self.say(f"❌ {bad}")
            return
        stopped = stop_own_llm()
        self.say("🧠 local model will run in " + ("normal memory (slower, graphics card stays free)"
                 if b.get_active() else "graphics memory (faster)")
                 + (f"; stopped the running copy ({stopped}) so it restarts that way" if stopped else ""))

    def show_phone(self):
        from .phonesetup import PhoneSetup
        if getattr(self, "_phone", None) is not None and self._phone.get_visible():
            return self._phone.present()              # one window, not one per click
        self._phone = PhoneSetup(self)

    def show_voice(self):
        from .voicesetup import VoiceSetup
        if getattr(self, "_voice", None) is not None and self._voice.get_visible():
            return self._voice.present()
        self._voice = VoiceSetup(self)

    def show_appearance(self):
        from .appearance import AppearanceDialog
        if getattr(self, "_appearance", None) is None:
            self._appearance = AppearanceDialog(self)
            self._appearance.connect("response", lambda d, *_: d.hide())
            self._appearance.connect("delete-event", lambda d, *_: d.hide() or True)
        self._appearance.show_all()
        self._appearance.present()

    def _light_theme(self):
        ok, c = self.get_style_context().lookup_color("theme_bg_color")
        return ok and (0.299 * c.red + 0.587 * c.green + 0.114 * c.blue) > 0.6

    # ---- building the window -----------------------------------------------------

    def _btn(self, label=None, icon=None, tip="", cb=None, style=None):
        b = Gtk.Button()
        box = Gtk.Box(spacing=6)
        if icon:
            box.pack_start(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON), False, False, 0)
        if label:
            box.pack_start(Gtk.Label(label=label), False, False, 0)
        b.add(box)
        tip = tip or helptext.tip(label or "")
        if tip:
            b.set_tooltip_text(tip)
        if cb:
            b.connect("clicked", lambda *_: cb())
        if style:
            b.get_style_context().add_class(style)
        return b

    # ---- the top bar and menu: three layouts, chosen in Appearance ---------------------

    LAYOUTS = [("clean", "Clean", "A few things on top. Buttons for a session appear below the "
                "list when you select one. The default."),
               ("icons", "Icons", "Small buttons on top, and a menu of big tiles."),
               ("sidebar", "Sidebar", "Almost nothing on top: the menu sits at the bottom left.")]

    def build_header(self):
        self.header = Gtk.HeaderBar(show_close_button=True, title="Musterpoint")
        self.set_titlebar(self.header)
        self.search_btn = Gtk.ToggleButton()
        self.search_btn.set_tooltip_text("Search   Ctrl+F")
        self.load_btn = Gtk.Button(label="CPU …", relief=Gtk.ReliefStyle.NONE)
        self.load_btn.get_style_context().add_class("sb-load")
        self.load_btn.set_no_show_all(True)
        self.load_btn.connect("clicked", lambda *_: self.go_machine())
        self.bin_imgs, self.bin_full = [], False
        self.build_toggles()
        self.agent, self.agents_here = self.ui.get("agent", "all"), ["claude"]
        self.layout = self.ui.get("layout", "clean")
        if self.layout not in [k for k, _n, _d in self.LAYOUTS]:
            self.layout = "clean"
        self.fill_header()

    def set_layout(self, key):
        if key == self.layout:
            return
        self.layout = self.ui["layout"] = key
        self.fill_header()
        self.update_actions()
        self.save_ui()

    def _icon(self, icon, tip, cb):
        return self._btn(None, icon, tip, cb)

    def fill_header(self):
        hb = self.header
        for c in hb.get_children():
            hb.remove(c)
        for w in self.toggles:                       # kept: only moved to the new menu
            if w.get_parent():
                w.get_parent().remove(w)
        self.bin_imgs = []
        for c in self.search_btn.get_children():
            self.search_btn.remove(c)
        find = Gtk.Box(spacing=6)
        find.pack_start(Gtk.Image.new_from_icon_name("edit-find-symbolic", Gtk.IconSize.BUTTON),
                        False, False, 0)
        if self.layout != "icons":
            find.pack_start(Gtk.Label(label="Find"), False, False, 0)
        self.search_btn.add(find)
        new = self._btn("New", "list-add-symbolic", "Start a new session   Ctrl+N", self.on_new,
                        "suggested-action")
        if self.layout == "sidebar":
            hb.pack_end(new)
            hb.pack_end(self.search_btn)
            hb.pack_end(self.load_btn)
        else:
            hb.pack_start(new)
            if self.layout == "icons":
                for icon, tip, cb in (
                        ("media-playback-start-symbolic", "Open the selected sessions   Enter",
                         self.on_open),
                        ("phone-symbolic", "Show the selected open sessions in the Claude app",
                         lambda: self.on_remote(True)),
                        ("mail-send-symbolic", "Next message for the selected session",
                         self.on_next),
                        ("go-jump-symbolic", "Hand over and continue in a new session",
                         self.on_handover),
                        ("folder-symbolic", "Move the selected sessions to another folder "
                         "(your files don't move)", self.on_move),
                        ("edit-delete-symbolic", f"Move the selected sessions to the Bin "
                         f"({BIN_DAYS} days to restore)   Delete", self.on_bin)):
                    hb.pack_start(self._icon(icon, tip, cb))
            if self.layout == "clean" and len(self.agents_here) > 1:
                hb.pack_start(self.agent_switch() if len(self.agents_here) <= 4 else self.agent_pick())
            menu = Gtk.MenuButton()
            menu.add(Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON))
            menu.set_tooltip_text("Main menu")
            menu.set_popover(self.build_menu(menu))
            hb.pack_end(menu)
            hb.pack_end(self.search_btn)
            hb.pack_end(self.load_btn)
        if self.layout != "clean" and len(self.agents_here) > 1:
            (hb.pack_start if self.layout == "sidebar" else hb.pack_end)(self.agent_pick())
        self.header.show_all()
        if hasattr(self, "side_tools"):
            self.fill_sidebar()                      # its Settings hold the same switches
        self.update_bin_icon(self.bin_full)

    def agent_names(self):
        return [("all", "All")] + [(a, agents.NAMES[a]) for a in self.agents_here]

    def agent_switch(self):
        """One button per tool (Claude, Codex, OpenCode)."""
        box = Gtk.Box()
        box.get_style_context().add_class("linked")
        box.get_style_context().add_class("sb-seg")
        first = None
        for key, name in self.agent_names():
            b = Gtk.RadioButton.new_from_widget(first)
            first = first or b
            inner = Gtk.Box(spacing=6)
            if key != "all":
                inner.pack_start(Gtk.Image.new_from_pixbuf(badge(key, 16)), False, False, 0)
            inner.pack_start(Gtk.Label(label=name), False, False, 0)
            if key not in ("all", "claude") and not agents.program(key):
                inner.set_opacity(0.45)
                b.set_tooltip_text(f"{name} isn't installed here. Its old chats can still be read.")
            b.add(inner)
            b.set_mode(False)
            b.set_active(self.agent == key)
            b.connect("toggled", lambda b, k=key: b.get_active() and self.set_agent(k))
            box.pack_start(b, False, False, 0)
        return box

    def agent_pick(self):
        c = Gtk.ComboBoxText()
        for key, name in self.agent_names():
            gone = key not in ("all", "claude") and not agents.program(key)
            c.append(key, "All tools" if key == "all" else name + (" (not installed)" if gone else ""))
        c.set_active_id(self.agent)
        c.connect("changed", lambda c: self.set_agent(c.get_active_id()))
        return c

    def set_agent(self, key):
        if key == self.agent:
            return
        self.agent = self.ui["agent"] = key
        self.icon_col.set_visible(key == "all" and len(self.agents_here) > 1)
        self.filter.refilter()
        self._nav_sig = None
        self.rebuild_nav()
        self.save_ui()

    def agents_changed(self):
        here = [a for a in agents.NAMES if a == "claude" or any(
            agents.agent_of(s) == a for s in self.sessions)]
        if here != self.agents_here:
            self.agents_here = here
            if self.agent != "all" and self.agent not in here:
                self.agent = self.ui["agent"] = "all"
            self.icon_col.set_visible(self.agent == "all" and len(here) > 1)
            self.fill_header()

    def only_claude(self, ids):
        return all(agents.agent_of(self.by_id[i]) == "claude" for i in ids if i in self.by_id)

    def update_bin_icon(self, full):
        """A full or an empty bin, instead of a number."""
        self.bin_full = full
        for im in self.bin_imgs:
            im.set_from_icon_name("user-trash-full-symbolic" if full else "user-trash-symbolic",
                                  im.get_icon_name()[1])        # same size as its neighbours

    def build_toggles(self):
        def check(label, on, cb, tip=""):
            b = Gtk.CheckButton(label=label)
            b.set_active(on)
            b.set_tooltip_text(tip or None)
            if cb:
                b.connect("toggled", cb)
            return b
        st = load_state()
        self.cpu_model = check("Run my local model in normal memory", core_device() == "cpu",
                               self.on_cpu_model, "Slower, but leaves the graphics card free")
        self.show_small = check("Show very short sessions", self.ui.get("small", False),
                                lambda *_: (self.filter.refilter(), self.save_ui()))
        self.show_side = check("Show details panel", self.ui.get("side", True),
                               lambda b: self.fit_side())
        self.show_log = check("Show activity log", self.ui.get("log", True),
                              lambda b: self.logbox.set_visible(b.get_active()))
        self.auto_sum = check("Summarise new sessions automatically (local model)", self.ui.get("autosum", True),
                              None, "When you select a session that has no summary yet. An old summary is "
                              "kept; press Update summary to make a new one")
        self.auto_update = check("Update old summaries by themselves", update_by_itself(),
                                 lambda b: update_state(lambda st: st.__setitem__(
                                     "auto_update_summaries", b.get_active())),
                                 "Off: a summary is only made again when you press Update summary")
        alerts = [check(label, st["alerts"].get(key, True),
                        lambda b, k=key: update_state(
                            lambda st: st["alerts"].__setitem__(k, b.get_active())))
                  for key, label in (("needs", "Alert me when a session needs me"),
                                     ("finished", "Alert me when a session finishes"))]
        self.open_chat = check("Show open sessions as a chat in this window",
                               self.ui.get("open_chat", True), lambda *_: self.save_ui(),
                               "Off: bring its terminal window forward instead")
        self.check_hand = check("Have a fresh session check each handover",
                                self.ui.get("check_hand", True), lambda *_: self.save_ui(),
                                "It compares the handover with the whole conversation and adds what "
                                "is missing, before part 2 opens. Uses some of your Claude allowance")
        self.show_load_chk = check("Show the machine's load in the top bar", self.ui.get("show_load", True),
                                   lambda b: (self.ui.__setitem__("show_load", b.get_active()), self.save_ui(),
                                              self.update_load()),
                                   "Processor, graphics card and temperature, beside Find. Click it for the "
                                   "Machine page")
        from . import limits as _lim
        self.live_claude = check("Live Claude limits (adds a small status line to Claude Code)",
                                 _lim.statusline_state() == "ours", self.on_live_claude,
                                 "Claude Code then hands Musterpoint your weekly and 5-hour use after every reply, "
                                 "and shows them in one line at the bottom of each session. Off removes it again.")
        self.perm_hook = check("Answer permission questions here (adds a small hook to Claude Code)",
                               _lim.permission_hook_state(), self.on_perm_hook,
                               "Claude hands each step it asks permission for to Musterpoint, so Musterpoint can "
                               "show you the whole step and check the question before offering Allow. It decides "
                               "nothing itself. Off removes the hook again.")
        self.toggles = [self.check_hand, self.open_chat, self.show_load_chk, self.live_claude, self.perm_hook,
                        self.show_small, self.show_side,
                        self.show_log, self.auto_sum,
                        self.auto_update,
                        self.cpu_model] + alerts

    def on_live_claude(self, b):
        from . import limits
        problem = limits.set_statusline(b.get_active())
        if problem:
            self.say(f"  ❌ Live Claude limits: {problem}")
            b.handler_block_by_func(self.on_live_claude)
            b.set_active(limits.statusline_state() == "ours")
            b.handler_unblock_by_func(self.on_live_claude)
        else:
            self.say("  ✅ Live Claude limits " + ("on: sessions show them after their next reply"
                                                  if b.get_active() else "off"))

    def on_perm_hook(self, b):
        from . import limits
        problem = limits.set_permission_hook(b.get_active())
        if problem:
            self.say(f"  ❌ Answer permission questions: {problem}")
            b.handler_block_by_func(self.on_perm_hook)
            b.set_active(limits.permission_hook_state())
            b.handler_unblock_by_func(self.on_perm_hook)
        else:
            self.say("  ✅ Answer permission questions here " + ("on: sessions use it from their next question"
                                                              if b.get_active() else "off"))

    def menu_items(self):
        """(section, icon, label, short label, action)"""
        return [("Sessions", "BIN", "Bin", "Bin", self.show_bin),
                ("Sessions", "view-refresh-symbolic", "Reopen what was open before", "Reopen",
                 self.on_reopen),
                ("Sessions", "starred-symbolic", "Summarise and sort all…", "Summarise",
                 self.on_summarise_all),
                ("Sessions", "media-playback-pause-symbolic", "Pause all…", "Pause",
                 lambda: self.on_pause_reboot("pause")),
                ("Sessions", "system-reboot-symbolic", "Pause and reboot…", "Reboot",
                 self.on_pause_reboot),
                ("Sessions", "view-list-symbolic", "Find family links…", "Family",
                 self.on_family_find),
                ("Set up", "preferences-desktop-theme-symbolic", "Appearance…", "Looks",
                 self.show_appearance),
                ("Set up", "audio-input-microphone-symbolic", "Voice…", "Voice", self.show_voice),
                ("Set up", "phone-symbolic", "Phone page…", "Phone", self.show_phone),
                ("Set up", "preferences-system-symbolic", "Settings", "Settings", "SETTINGS")]

    def _menu_row(self, icon, label, cb, end=""):
        b = Gtk.Button(relief=Gtk.ReliefStyle.NONE)
        b.get_style_context().add_class("sb-menurow")
        row = Gtk.Box(spacing=12)
        im = Gtk.Image.new_from_icon_name("user-trash-symbolic" if icon == "BIN" else icon,
                                          Gtk.IconSize.BUTTON)
        if icon == "BIN":
            self.bin_imgs.append(im)
        row.pack_start(im, False, False, 0)
        row.pack_start(Gtk.Label(label=label, xalign=0), True, True, 0)
        if end:
            row.pack_end(Gtk.Label(label=end), False, False, 0)
        b.add(row)
        if helptext.tip(label):
            b.set_tooltip_text(helptext.tip(label))
        b.connect("clicked", lambda *_: cb())
        return b

    def build_menu(self, relative, only_settings=False):
        pop = Gtk.Popover(relative_to=relative)
        pop.get_style_context().add_class("sb-menu")
        stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT,
                          transition_duration=140, vhomogeneous=False, interpolate_size=True)

        def run(cb):
            pop.popdown()
            cb()

        def settings():
            stack.set_visible_child_name("settings")
        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=10, spacing=1)
        if not only_settings and self.layout == "icons":
            grid = Gtk.Grid(column_spacing=8, row_spacing=8, column_homogeneous=True)
            for n, (_sec, icon, label, short, cb) in enumerate(self.menu_items()):
                b = Gtk.Button(relief=Gtk.ReliefStyle.NONE)
                b.get_style_context().add_class("sb-tile")
                b.set_tooltip_text(label + (": " + helptext.tip(label) if helptext.tip(label) else ""))
                v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                im = Gtk.Image.new_from_icon_name("user-trash-symbolic" if icon == "BIN" else icon,
                                                  Gtk.IconSize.LARGE_TOOLBAR)
                if icon == "BIN":
                    self.bin_imgs.append(im)
                v.add(im)
                v.add(Gtk.Label(label=short))
                b.add(v)
                b.connect("clicked", lambda _b, cb=cb: settings() if cb == "SETTINGS" else run(cb))
                grid.attach(b, n % 3, n // 3, 1, 1)
            main.add(grid)
        elif not only_settings:
            last = None
            for sec, icon, label, _short, cb in self.menu_items():
                if sec != last:
                    last = sec
                    h = Gtk.Label(label=sec.upper(), xalign=0)
                    h.get_style_context().add_class("sb-navhead")
                    main.add(h)
                main.add(self._menu_row(icon, label, settings if cb == "SETTINGS"
                                        else (lambda cb=cb: run(cb)),
                                        "›" if cb == "SETTINGS" else ""))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=12, spacing=6)
        if not only_settings:
            box.add(self._menu_row("go-previous-symbolic", "Settings",
                                   lambda: stack.set_visible_child_name("main")))
        for w in self.toggles:
            box.add(w)
        helper = Gtk.Label(xalign=0)
        helper.get_style_context().add_class("sb-dim")
        box.add(helper)
        keys = Gtk.Label(xalign=0)
        keys.set_markup("<small>Ctrl+N new · Enter open · Delete to Bin · Ctrl+F find\n"
                        "F2 rename · Ctrl+D favourite · F11 full screen · Ctrl+R refresh\n"
                        "Ctrl+click or Shift+click picks several · right-click for more</small>")
        keys.get_style_context().add_class("sb-dim")
        box.add(keys)
        stack.add_named(main, "main")
        stack.add_named(box, "settings")
        stack.show_all()
        stack.set_visible_child_name("settings" if only_settings else "main")

        def shown(*_):
            helper.set_markup("<small>Background helper: " + (
                "running ✓" if self.helper_running() else "not running (it starts at login)")
                + "</small>")
            stack.set_visible_child_name("settings" if only_settings else "main")
        pop.connect("show", shown)
        pop.add(stack)
        return pop

    def fill_sidebar(self):
        """The Sidebar layout's menu, at the bottom left."""
        for c in self.side_tools.get_children():
            self.side_tools.remove(c)
        self.side_tools.set_visible(self.layout == "sidebar")
        if self.layout != "sidebar":
            return
        for _sec, icon, label, _short, cb in self.menu_items():
            if cb != "SETTINGS":
                self.side_tools.add(self._menu_row(icon, label, cb))
                continue
            b = Gtk.MenuButton(relief=Gtk.ReliefStyle.NONE)
            b.get_style_context().add_class("sb-menurow")
            row = Gtk.Box(spacing=12)
            row.pack_start(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON), False, False, 0)
            row.pack_start(Gtk.Label(label=label, xalign=0), True, True, 0)
            b.add(row)
            b.set_popover(self.build_menu(b, only_settings=True))
            self.side_tools.add(b)
        for c in self.side_tools.get_children():     # the box itself ignores show_all
            c.show_all()
        self.update_bin_icon(self.bin_full)

    def build_actions(self):
        """Buttons for the selected sessions, below the list (not in the Icons layout)."""
        self.actions = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_UP,
                                    transition_duration=120)
        bar = Gtk.Box(spacing=6, margin=8)
        bar.get_style_context().add_class("sb-actions")
        self.act_count = Gtk.Label(xalign=0)
        self.act_count.get_style_context().add_class("sb-dim")
        bar.pack_start(self.act_count, False, False, 6)
        self.act = {}
        for key, label, icon, tip, cb in (
                ("open", "Open", "media-playback-start-symbolic", "Enter", self.on_open),
                ("on", "Phone on", "phone-symbolic", "Show open sessions in the Claude app",
                 lambda: self.on_remote(True)),
                ("off", "Phone off", None, "Remove open sessions from the Claude app (they keep "
                 "running here)", lambda: self.on_remote(False)),
                ("next", "Next message", "mail-send-symbolic", "", self.on_next),
                ("move", "Move", "folder-symbolic", "To another folder (your files don't move)",
                 self.on_move),
                ("bin", "Bin", "edit-delete-symbolic", f"{BIN_DAYS} days to restore   Delete",
                 self.on_bin)):
            self.act[key] = self._btn(label, icon, tip, cb)
            bar.pack_start(self.act[key], False, False, 0)
        sw = Gtk.ScrolledWindow()                    # never forces the window wider
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        sw.add(bar)
        self.actions.add(sw)
        return self.actions

    def update_actions(self):
        if not hasattr(self, "actions"):
            return
        ids = [i for i in self.selected_ids() if i in self.by_id]
        self.actions.set_reveal_child(bool(ids) and self.layout != "icons")
        self.act_count.set_text(f"{len(ids)} selected")
        live = [i for i in ids if i in self.live]
        self.act["open"].set_sensitive(bool(ids))
        self.act["on"].set_sensitive(any(not self.live[i]["remote"] for i in live))
        self.act["off"].set_sensitive(any(self.live[i]["remote"] for i in live))
        cl = self.only_claude(ids)
        self.act["next"].set_sensitive(len(ids) == 1 and bool(live) and cl)
        for k in ("move", "bin"):
            self.act[k].set_sensitive(bool(ids) and cl)
        if not cl:
            self.act["on"].set_sensitive(False)
            self.act["off"].set_sensitive(False)

    def helper_running(self):
        try:
            pid = int(open(os.path.join(STATE, "watch.pid")).read())
            return b"--watch" in open(f"/proc/{pid}/cmdline", "rb").read()
        except (OSError, ValueError):
            return False

    def build_left(self):
        box = Gtk.Box()
        self.nav = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.nav.get_style_context().add_class("sb-nav")
        self.nav.connect("row-selected", self.on_nav)
        self.nav.set_header_func(self._nav_header, None)
        self.nav.connect("row-activated", lambda *_: self.chat and self.hide_chat())
        nsw = Gtk.ScrolledWindow()
        nsw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        nsw.set_size_request(210, -1)
        nsw.add(self.nav)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        left.get_style_context().add_class("sb-side")
        left.pack_start(nsw, True, True, 0)
        self.side_tools = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=8)
        self.side_tools.set_no_show_all(True)
        left.pack_start(self.side_tools, False, False, 0)
        self.fill_sidebar()
        box.pack_start(left, False, False, 0)
        self.view_key = self._start_view or self.ui.get("view", "all")
        self.pages = Gtk.Stack()          # instant switch between pages
        self.pages.connect("notify::visible-child", lambda *_: self.fit_side())
        self.pages.connect("notify::visible-child", lambda *_: getattr(self, "chat", None)
                           and self.chat.make_room())
        self.pages.add_named(self.build_list(), "list")
        self.pages.add_named(self.build_needs(), "needs")
        self.pages.add_named(self.build_today(), "today")
        self.pages.add_named(self.build_usage(), "usage")
        self.pages.add_named(self.build_machine(), "machine")
        self.chat = None                              # made the first time it's needed
        box.pack_start(self.pages, True, True, 0)
        return box

    def _nav_header(self, row, before, _d):
        h = getattr(row, "head", None)
        if h and (before is None or getattr(before, "head", None) != h):
            l = Gtk.Label(label=h.upper(), xalign=0)
            l.get_style_context().add_class("sb-navhead")
            row.set_header(l)
        else:
            row.set_header(None)

    def nav_rows(self):
        """(key, label, count, section) for the sidebar."""
        small = self.show_small.get_active()
        vis = [s for s in self.sessions if not s["archived"]          # same rules as the list
               and (small or not is_small(s) or s["id"] in self.live)
               and self.agent in ("all", agents.agent_of(s))]
        st = load_state()
        needs = self.needs_count(st)
        rows = [("all", "🗂  All sessions", len(vis), "Views"),
                ("needs", "⏳  Needs you", needs, "Views"),
                ("today", "☀  Today", 0, "Views"),
                ("usage", "📊  Usage", 0, "Views"),
                ("machine", "💻  Machine", 0, "Views"),
                ("fav", "⭐  Favourites", sum(1 for s in vis if s["fav"]), "Views"),
                ("open", "●  Open now", sum(1 for s in vis if s["id"] in self.live), "Views")]
        for g in GROUPS:
            n = sum(1 for s in vis if s["group"] == g)
            if n:
                rows.append((f"group:{g}", g, n, "Groups"))
        n = sum(1 for s in vis if not s["group"])
        if n:
            rows.append(("group:", "Not sorted yet", n, "Groups"))
        rows.append(("archived", "🗄  Archived", sum(1 for s in self.sessions if s["archived"]),
                     "Other"))
        return rows

    def rebuild_nav(self):
        rows = self.nav_rows()
        sig = [(k, n) for k, _l, n, _h in rows]
        if sig == getattr(self, "_nav_sig", None):
            return
        self._nav_sig = sig
        self._nav_building = True
        for c in self.nav.get_children():
            self.nav.remove(c)
        select = None
        for key, label, n, head in rows:
            r = Gtk.ListBoxRow()
            r.key, r.head = key, head
            b = Gtk.Box(spacing=8)
            b.pack_start(Gtk.Label(label=label, xalign=0, ellipsize=Pango.EllipsizeMode.END),
                         True, True, 0)
            c = Gtk.Label(label=str(n) if n else "")
            c.get_style_context().add_class("sb-count")
            if key == "needs" and n:
                c.set_markup(f'<b><span foreground="{AMBER}">{n}</span></b>')
            b.pack_end(c, False, False, 0)
            r.add(b)
            self.nav.add(r)
            if key == self.view_key:
                select = r
        self.nav.show_all()
        self.nav.select_row(select or self.nav.get_row_at_index(0))
        self._nav_building = False

    PAGES = {"needs": "render_needs", "today": "render_today", "usage": "render_usage",
             "machine": "render_machine"}

    def on_nav(self, _lb, row):
        if row is None:
            return
        if getattr(self, "_nav_building", False) and row.key == self.view_key:
            if self.pages.get_visible_child_name() == "chat":
                return                                # a refresh must not close the chat
            if row.key in self.PAGES and not getattr(self, "_page_shown", None) == row.key:
                getattr(self, self.PAGES[row.key])()    # e.g. opened with --today
                self._page_shown = row.key
            self.pages.set_visible_child_name(row.key if row.key in self.PAGES else "list")
            return
        self.view_key = row.key
        self.ui["view"] = row.key
        if row.key in self.PAGES:
            getattr(self, self.PAGES[row.key])()
            self.pages.set_visible_child_name(row.key)
        else:
            self.pages.set_visible_child_name("list")
            self.filter.refilter()

    WIDE = ("machine", "usage")                       # pages that need the room: no details panel

    def fit_side(self):
        """The details panel shows when you want it, except on pages that need the room."""
        side = getattr(self, "side", None)
        if side is None or not hasattr(self, "pages"):
            return
        side.set_visible(self.show_side.get_active() and self.pages.get_visible_child_name() not in self.WIDE)

    # ---- Today (daily digest) --------------------------------------------------------

    def _page(self, wide=False):
        sw = Gtk.ScrolledWindow()
        # a wide page scrolls sideways when the window is narrow, instead of stopping it getting smaller
        sw.set_policy(Gtk.PolicyType.AUTOMATIC if wide else Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=8, margin_bottom=16)
        sw.add(box)
        return sw, box

    def build_today(self):
        sw, self.today_box = self._page()
        return sw

    def _section(self, box, title, items, icon=""):
        if not items:
            return
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.get_style_context().add_class("sb-card")
        h = Gtk.Label(xalign=0)
        h.set_markup(f"<b>{icon} {_esc(title)}</b>")
        card.pack_start(h, False, False, 0)
        for it in items:
            l = Gtk.Label(xalign=0, label="• " + it)
            l.set_line_wrap(True)
            l.set_selectable(True)
            card.pack_start(l, False, False, 0)
        box.pack_start(card, False, False, 0)

    def render_today(self, busy=False, error=None):
        for c in self.today_box.get_children():
            self.today_box.remove(c)
        rec = latest_digest()
        top = Gtk.Box(spacing=10, margin_start=16, margin_end=16, margin_bottom=6)
        t = Gtk.Label(xalign=0)
        when = (f"{'today' if rec['day'] == time.strftime('%Y-%m-%d') else rec['day']}, "
                f"written {ago(rec['made_at'])} by your local model") if rec else "not written yet"
        t.set_markup(f"<big><b>☀ Today</b></big>\n<small><span alpha='60%'>The last day across all "
                     f"your sessions · {_esc(when)}</span></small>")
        top.pack_start(t, True, True, 0)
        if busy:
            sp = Gtk.Spinner()
            sp.start()
            top.pack_end(sp, False, False, 0)
        else:
            top.pack_end(self._btn("Write it now" if not rec else "Write again",
                                   "view-refresh-symbolic", "Ask your local model for a fresh "
                                   "digest of the last 24 hours", self.on_make_digest), False, False, 0)
        self.today_box.pack_start(top, False, False, 0)
        if error:
            e = Gtk.Label(xalign=0, label=f"Couldn't write the digest: {error}", margin_start=16)
            e.get_style_context().add_class("sb-dim")
            self.today_box.pack_start(e, False, False, 0)
        if rec:
            d = rec["digest"]
            hl = Gtk.Label(xalign=0, margin_start=16, margin_end=16, margin_top=4, margin_bottom=6)
            hl.set_line_wrap(True)
            hl.set_markup(f"<span size='large'>{_esc(d.get('headline', ''))}</span>")
            self.today_box.pack_start(hl, False, False, 0)
            self._section(self.today_box, "Waiting on you", d.get("waiting_on_you"), "⏳")
            self._section(self.today_box, "Done", d.get("done"), "✅")
            self._section(self.today_box, "Worth doing today", d.get("suggestions"), "💡")
        elif not busy:
            l = Gtk.Label(label="With a local model set up, the background helper writes this every "
                                "morning after 6. Or press “Write it now”.", margin=30)
            l.set_line_wrap(True)
            l.get_style_context().add_class("sb-dim")
            self.today_box.pack_start(l, False, False, 0)
        self.today_box.show_all()

    def on_make_digest(self):
        self.render_today(busy=True)

        def work():
            ok, rec = make_digest(self.sessions)
            GLib.idle_add(self.render_today, False, None if ok else rec)
            GLib.idle_add(self.say, "☀ daily digest " + (f"written in {rec['seconds']} s" if ok
                                                          else f"failed: {rec}"))
        threading.Thread(target=work, daemon=True).start()

    # ---- Machine: what is using the computer, and which session started it -------------

    def build_machine(self):
        sw, self.machine_box = self._page(wide=True)
        self.machine_adv = self.ui.get("machine_adv", False)
        return sw

    def machine_sample(self):
        """A fresh reading (the sampler compares it with the last one for the busy numbers)."""
        from . import machine
        if not hasattr(self, "_sampler"):
            self._sampler = machine.Sampler()       # busy numbers need two readings to compare
            machine.sample(self._sampler, dict(self.live), list(self.sessions))
            time.sleep(0.25)
        elif getattr(self, "_mach", None) and time.time() - self._sampler.at < 1.0:
            return self._mach                         # too soon to say how busy anything is: reuse
        from . import hardware
        m = machine.sample(self._sampler, dict(self.live), list(self.sessions))
        try:
            m["hw"] = hardware.levels()
            m["modes"], m["mode"] = hardware.power_modes()
        except Exception:
            m["hw"], m["modes"], m["mode"] = {}, None, None
        self._mach = m
        return m

    @staticmethod
    def _gb(n):
        return f"{n / 2**30:.1f} GB" if n >= 2**30 else f"{n / 2**20:.0f} MB"

    def load_text(self, m):
        """The slim line in the top bar: processor, graphics card, temperature."""
        parts = [f"CPU {m['cpu']:.0f}%" if m["cpu"] is not None else "CPU …"]
        if m["gpu"] and m["gpu"]["util"] is not None:
            parts.append(f"GPU {m['gpu']['util']:.0f}%")
        elif m["igpu"] is not None:
            parts.append(f"GPU {m['igpu']}%")
        if m["temp"]:
            parts.append(f"{m['temp']:.0f}°C")
        return " · ".join(parts)

    def update_load(self, wait=False):
        """Every few seconds: read the machine in the background (a slow graphics driver must never
        freeze the window), then show it in the top bar and, when it is shown, the Machine page."""
        btn = getattr(self, "load_btn", None)
        if not btn:
            return
        show = self.ui.get("show_load", True)
        page = self.view_key == "machine" and self.pages.get_visible_child_name() == "machine"
        if not show:
            btn.hide()
            if not page:
                return
        if wait:
            self._load_done(self._safe_sample())
            return
        if getattr(self, "_sampling", False):
            return                                    # one reading at a time
        self._sampling = True

        def work():
            m = self._safe_sample()
            GLib.idle_add(lambda: (self._load_done(m), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _safe_sample(self):
        try:
            return self.machine_sample()
        except Exception as e:                        # a missing tool must never stop the window
            return e

    def _load_done(self, m):
        self._sampling = False
        btn = self.load_btn
        if not isinstance(m, Exception):
            self._remember(m)
        if isinstance(m, Exception):
            btn.set_label("load: ?")
            btn.set_tooltip_text(f"Couldn't read the machine's load: {m}")
            return
        if self.ui.get("show_load", True):
            btn.set_label(self.load_text(m))
            hot = (m["temp"] or 0) >= 90 or bool(m["gpu"] and (m["gpu"]["util"] or 0) >= 80)
            ctx = btn.get_style_context()
            (ctx.add_class if hot else ctx.remove_class)("sb-hot")
            top = [g for g in m["groups"] if g["kind"] not in ("system",)][:3]
            btn.set_tooltip_text("Busiest now:\n" + "\n".join(
                f"• {g['title'][:50]}: CPU {g['cpu']:.0f}%, {self._gb(g['rss'])}"
                + (f", graphics {self._gb(g['gpu'])}" if g["gpu"] else "") for g in top)
                + "\n\nClick for the Machine page: what each session is using, pause, Focus mode.")
            btn.show()
        if self.view_key == "machine" and self.pages.get_visible_child_name() == "machine":
            self.render_machine(fresh=not getattr(self, "_mach_sig", None))

    def _remember(self, m):
        """Keep the last 10 minutes of each level for the gauges' lines."""
        from collections import deque
        h = self.__dict__.setdefault("_hist", {})
        for k, v in self._levels(m).items():
            h.setdefault(k, deque(maxlen=120)).append(v[0])

    def _levels(self, m):
        """{gauge: (percent, big text, small text)} from one reading."""
        g, hw = m.get("gpu") or {}, m.get("hw") or {}
        out = {}
        sub = []
        if hw.get("cpu_mhz"):
            sub.append(f"{hw['cpu_mhz'] / 1000:.1f} GHz")
        if hw.get("cpu_watts"):
            sub.append(f"{hw['cpu_watts']:.0f} W")
        out["cpu"] = (m["cpu"], f"{m['cpu']:.0f}%" if m["cpu"] is not None else "…", " · ".join(sub))
        if g:
            sub = [f"{g['temp']:.0f}°C"] if g.get("temp") else []
            if g.get("power"):
                sub.append(f"{g['power']:.0f} W")
            out["gpu"] = (g.get("util"), f"{g['util']:.0f}%" if g.get("util") is not None else "?", " · ".join(sub))
            if g.get("mem_total"):
                pct = 100 * g["mem_used"] / g["mem_total"]
                out["vram"] = (pct, self._gb(g["mem_used"]), f"of {self._gb(g['mem_total'])}")
        elif m.get("igpu") is not None:
            out["gpu"] = (m["igpu"], f"{m['igpu']}%", "built-in")
        if m.get("mem_total"):
            pct = 100 * m["mem_used"] / m["mem_total"]
            sw = f" · swap {self._gb(hw['swap_used'])}" if hw.get("swap_used") else ""
            out["mem"] = (pct, self._gb(m["mem_used"]), f"of {self._gb(m['mem_total'])}{sw}")
        if m.get("temp"):
            bits = [f"graphics {g['temp']:.0f}°C"] if g.get("temp") else []
            if hw.get("drives"):
                bits.append(f"drives {max(hw['drives']):.0f}°C")
            out["temp"] = (m["temp"], f"{m['temp']:.0f}°C", " · ".join(bits) or "processor")
        fans = hw.get("fans") or []
        if fans:
            pcts = [100 * f["rpm"] / f["max"] for f in fans if f.get("max")]
            avg = sum(f["rpm"] for f in fans) / len(fans)
            mode = {"max": "Max", "auto": "Auto", "manual": "Manual"}.get(hw.get("fan_mode"), "")
            out["fans"] = (sum(pcts) / len(pcts) if pcts else None, f"{avg / 1000:.1f}k", f"rpm · {mode}".strip(" ·"))
        return out

    GAUGES = (("cpu", "Processor"), ("temp", "Temperature"), ("gpu", "Graphics"), ("mem", "Memory"),
              ("vram", "Graphics memory"), ("fans", "Fans"))

    def _fill_gauges(self, m):
        lv, hist = self._levels(m), getattr(self, "_hist", {})
        for k, gauge in getattr(self, "_gauges", {}).items():
            if k in lv:
                gauge.set(lv[k][0], lv[k][1], lv[k][2], hist.get(k, ()))
        info = getattr(self, "_mach_info", None)
        if info:
            hw, bits = m.get("hw") or {}, []
            if hw.get("drives"):
                bits.append("Drives " + " · ".join(f"{t:.0f}°C" for t in hw["drives"]))
            bats = hw.get("batteries") or []
            where = "On mains" if hw.get("mains") else "On battery" if hw.get("mains") is False else ""
            batt = ", ".join(f"battery {b['percent']:.0f}% ({b['status'].lower()})" for b in bats)
            if where or batt:
                bits.append(", ".join(x for x in (where, batt) if x))
            if hw.get("cpu_mhz_max"):
                bits.append(f"processor up to {hw['cpu_mhz_max'] / 1000:.1f} GHz")
            info.set_text("  ·  ".join(bits))
        self._fill_controls(m)

    def go_machine(self):
        for r in self.nav.get_children():
            if getattr(r, "key", "") == "machine":
                self.nav.select_row(r)

    def render_machine(self, fresh=True):
        from . import machine
        if not getattr(self, "_mach", None):
            box = self.machine_box                    # the very first reading comes in a moment
            if not box.get_children():
                l = Gtk.Label(label="Reading the machine…", margin=30)
                l.get_style_context().add_class("sb-dim")
                box.pack_start(l, False, False, 0)
                box.show_all()
            self.update_load()
            return
        elif fresh:
            self.update_load()                        # newer numbers follow in a moment
        m = self._mach
        held = machine.paused()
        game = held.get("_game") or []
        shown = [g for g in m["groups"] if self.machine_adv or g["paused"] or g["heavy"]
                 or (g["kind"] in ("job", "service") and g["cpu"] >= 1)]
        sig = ([(g["key"], g["paused"], len(self._share(g))) for g in shown], bool(game), self.machine_adv,
               sorted(self._levels(m)))                 # a sensor coming or going draws the page again
        if not fresh and sig == getattr(self, "_mach_sig", None):
            for g in shown:                           # same rows: just new numbers
                bars = getattr(self, "_mach_nums", {}).get(g["key"])
                if bars:
                    for (l, bar, label), (_lab, pct, text) in zip(bars, self._share(g)):
                        l.set_markup(f"<small><span alpha='60%'>{label}</span> <b>{_esc(text)}</b></small>")
                        bar.set_value(max(0.0, min(100.0, pct)))
            self._fill_gauges(m)
            if time.time() - getattr(self, "_sched_at", 0) > 20:
                self._fill_schedule()                 # an alarm may have started ringing
            return
        self._mach_sig, self._mach_nums, self._mach_tiles = sig, {}, {}
        box = self.machine_box
        for c in box.get_children():
            box.remove(c)
        t = Gtk.Label(xalign=0, margin_start=16, margin_end=16, margin_bottom=6)
        t.set_line_wrap(True)
        t.set_markup("<big><b>💻 Machine</b></big>\n<small><span alpha='60%'>What is using this computer right "
                     "now, and which session started it. Pausing freezes a job where it is; Resume carries "
                     "on from the same point.</span></small>")
        box.pack_start(t, False, False, 0)
        tiles = WrapBox(margin_start=14, margin_end=14)    # wraps onto more lines when narrow
        tiles.set_min_children_per_line(2)
        tiles.set_max_children_per_line(6)
        tiles.set_column_spacing(10)
        self._gauges = {}
        have = self._levels(m)
        for k, title in self.GAUGES:
            if k not in have:
                continue
            g = Gauge(title, (70, 90) if k == "temp" else (60, 85))
            c = Gtk.Box()
            c.get_style_context().add_class("sb-card")
            c.pack_start(g, True, True, 0)
            self._gauges[k] = g
            tiles.pack_start(c, True, True, 0)
        box.pack_start(tiles, False, False, 0)
        self._mach_info = Gtk.Label(xalign=0, margin_start=18, margin_end=16)
        self._mach_info.set_line_wrap(True)
        self._mach_info.get_style_context().add_class("sb-dim")
        box.pack_start(self._mach_info, False, False, 0)
        box.pack_start(self._mach_controls(m), False, False, 0)
        self._sched_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_start=14, margin_end=14,
                                  margin_top=4)
        box.pack_start(self._sched_box, False, False, 0)

        gm = Gtk.Box(spacing=12, margin_start=14, margin_end=14, margin_top=4)
        gm.get_style_context().add_class("sb-card")
        sw = Gtk.Switch(active=bool(game), valign=Gtk.Align.CENTER)
        sw.set_tooltip_text("Free the computer for what you are about to do yourself (a game, video editing, "
                            "a big export…). On: pauses every busy job your sessions or services started. "
                            "Never your own programs, games, browser or the desktop. Off: resumes exactly those.")
        gl = Gtk.Label(xalign=0)
        gl.set_line_wrap(True)
        n = len(machine.game_mode_targets(m))
        gl.set_markup("<b>🎯 Focus mode</b>  <small><span alpha='60%'>free the computer for your own work</span></small>\n<small>" + (
            f"On: {len(game)} job{'s' if len(game) != 1 else ''} paused. Turn it off to resume them."
            if game else (f"Pauses {n} busy job{'s' if n != 1 else ''} started by your sessions or services, "
                          "and keeps your games, browser and the desktop running." if n else
                          "Nothing busy to pause just now.")) + "</small>")
        gm.pack_start(gl, True, True, 0)
        gm.pack_end(sw, False, False, 0)
        sw.connect("state-set", lambda _s, on: (self.machine_game(on), False)[1])
        box.pack_start(gm, False, False, 0)

        head = Gtk.Box(spacing=8, margin_start=16, margin_end=16, margin_top=8)
        hl = Gtk.Label(xalign=0)
        hl.set_markup("<b>Busy now</b>" + ("" if self.machine_adv else
                      " <small><span alpha='60%'>(small programs hidden)</span></small>"))
        head.pack_start(hl, True, True, 0)
        adv = Gtk.CheckButton(label="Show everything, with details")
        adv.set_active(self.machine_adv)
        adv.set_tooltip_text("Also list small programs, the desktop and Musterpoint itself, with each "
                             "program's command and process number.")
        adv.connect("toggled", lambda b: (setattr(self, "machine_adv", b.get_active()),
                                          self.ui.__setitem__("machine_adv", b.get_active()), self.save_ui(),
                                          self.render_machine(fresh=False)))
        head.pack_end(adv, False, False, 0)
        box.pack_start(head, False, False, 0)
        if not shown:
            e = Gtk.Label(xalign=0, margin_start=16, label="Nothing is busy. Your machine is resting.")
            e.get_style_context().add_class("sb-dim")
            box.pack_start(e, False, False, 0)
        for g in shown:
            box.pack_start(self._mach_card(g), False, False, 0)
        box.show_all()
        self._fill_gauges(m)
        self._fill_schedule()

    # ---- Machine controls: power mode, fans, sleep ------------------------------------------

    MODE_NAMES = {"power-saver": "🍃 Power saver", "balanced": "⚖ Balanced", "performance": "🚀 Performance"}

    def _mach_controls(self, m):
        from . import hardware
        card = Gtk.Grid(column_spacing=12, row_spacing=10, margin_start=14, margin_end=14, margin_top=4)
        card.get_style_context().add_class("sb-card")
        self._ctl, row = {}, 0

        def head(text, tip):
            l = Gtk.Label(xalign=0, label=text)
            l.set_tooltip_text(tip)
            l.get_style_context().add_class("sb-dim")
            card.attach(l, 0, row, 1, 1)

        head("Power mode", "How much power the processor may use. Power saver runs cooler and quieter.")
        seg = Gtk.Box()
        seg.get_style_context().add_class("linked")
        for mode in m.get("modes") or []:
            b = Gtk.ToggleButton(label=self.MODE_NAMES.get(mode, mode))
            b.connect("toggled", self._on_mode, mode)
            seg.add(b)
            self._ctl["mode:" + mode] = b
        if not m.get("modes"):
            seg.add(Gtk.Label(label="not available here (needs power-profiles-daemon)"))
        card.attach(seg, 1, row, 1, 1)
        row += 1

        head("Fans", "Auto: the laptop's own fan curve. Max: full speed (a restart puts them back to auto).")
        fseg = Gtk.Box()
        fseg.get_style_context().add_class("linked")
        can = hardware.fan_command() is not None
        for mode, label in (("auto", "Auto"), ("max", "🌀 Max")):
            b = Gtk.ToggleButton(label=label)
            b.set_sensitive(can)
            b.connect("toggled", self._on_fans, mode)
            fseg.add(b)
            self._ctl["fans:" + mode] = b
        if not can:
            fseg.set_tooltip_text("No fan control is set up: name your fan command in the settings "
                                  "(fan_command, with {mode} for auto or max)")
        card.attach(fseg, 1, row, 1, 1)
        row += 1

        head("Sleep", "Put the laptop to sleep now, or once your sessions have finished their work.")
        sbox = WrapBox(hexpand=True)
        sbox.set_max_children_per_line(6)
        tool = hardware.sleep_tool()
        self._wake = Gtk.ComboBoxText()
        for wid, label in (("", "wake: as usual"), ("in:30", "wake in 30 min"), ("in:60", "wake in 1 hour"),
                           ("in:120", "wake in 2 hours"), ("at:07:00", "wake at 07:00"),
                           ("at:08:00", "wake at 08:00"), ("none", "don't wake")):
            self._wake.append(wid, label)
        self._wake.set_active_id("")
        self._wake.set_tooltip_text("When to wake it up again (as usual = 5 minutes before your next alarm, "
                                    "else 07:30)" if tool else "Needs a sleep tool (Settings: sleep_tool) to wake it by itself")
        self._wake.set_sensitive(bool(tool))
        for label, icon, tip, fn in (
                ("Sleep now", "weather-clear-night-symbolic", ("Sleep in a few seconds; your sleep tool says so "
                 "and waits if a session is still working." if tool else "Sleep straight away, after you say yes."),
                 lambda: self._sleep("now")),
                ("When my sessions finish", "alarm-symbolic", "Sleep once every Claude session has been quiet for "
                 "10 minutes (with a warning first).", lambda: self._sleep("done")),
                ("Screens off", "display-symbolic", "Screens dark, everything keeps running; move the mouse "
                 "to wake them.", lambda: self._sleep("screens")),
                ("Cancel", "process-stop-symbolic", "Cancel a sleep that is waiting for your sessions.",
                 lambda: self._sleep("cancel"))):
            sbox.pack_start(self._btn(label, icon, tip, fn))
        sbox.pack_start(self._wake)
        card.attach(sbox, 1, row, 1, 1)
        row += 1
        self._sleep_note = Gtk.Label(xalign=0)
        self._sleep_note.set_line_wrap(True)
        self._sleep_note.get_style_context().add_class("sb-dim")
        card.attach(self._sleep_note, 1, row, 1, 1)
        return card

    def _fill_controls(self, m):
        """Show the current power mode and fan mode on the buttons (without acting on them)."""
        ctl = getattr(self, "_ctl", None)
        if not ctl:
            return
        self._ctl_quiet = True
        try:
            for k, b in ctl.items():
                kind, val = k.split(":", 1)
                on = (m.get("mode") == val) if kind == "mode" else ((m.get("hw") or {}).get("fan_mode") == val)
                if b.get_active() != on:
                    b.set_active(on)
        finally:
            self._ctl_quiet = False
        if time.time() - getattr(self, "_sleep_checked", 0) > 30:
            self._sleep_checked = time.time()
            self._sleep_refresh()

    def _sleep_refresh(self):
        from . import hardware

        def work():
            try:
                st = hardware.sleep_status()
            except Exception:
                st = ""
            if not st and getattr(self, "_watch_done", None):
                st = "sleep when every session has been quiet for 10 minutes (watched by this window)"
            GLib.idle_add(lambda: (getattr(self, "_sleep_note", None) and self._sleep_note.set_text(
                ("⏳ Waiting to sleep: " + st) if st else ""), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _ctl_act(self, label, fn, group=None, after=None):
        """Run a control in the background, say how it went, then read the machine again. A group
        (power mode, fans) takes one change at a time: its buttons wait until the last one is done."""
        btns = [b for k, b in getattr(self, "_ctl", {}).items() if group and k.startswith(group + ":")]
        for b in btns:
            b.set_sensitive(False)

        def work():
            try:
                ok, msg = fn()
            except Exception as e:
                ok, msg = False, str(e)

            def done():
                self.say(f"  {'✅' if ok or ok is None else '❌'} {label}: {msg or 'done'}")
                for b in btns:
                    b.set_sensitive(True)
                if after:
                    after()
                self._mach_redraw()
                self._sleep_refresh()
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _pick(self, group, chosen):
        """Only the chosen button of a group stays pressed."""
        self._ctl_quiet = True
        try:
            for k, b in self._ctl.items():
                if k.startswith(group + ":"):
                    b.set_active(k == f"{group}:{chosen}")
        finally:
            self._ctl_quiet = False

    def _on_mode(self, b, mode):
        from . import hardware
        if getattr(self, "_ctl_quiet", False):
            return
        if not b.get_active():                        # a pressed mode stays pressed: pick another to change
            self._ctl_quiet = True
            b.set_active(True)
            self._ctl_quiet = False
            return
        self._pick("mode", mode)
        self._ctl_act("Power mode " + self.MODE_NAMES.get(mode, mode), lambda: hardware.set_power_mode(mode), "mode")

    def _on_fans(self, b, mode):
        from . import hardware
        if getattr(self, "_ctl_quiet", False):
            return
        if not b.get_active():
            self._ctl_quiet = True
            b.set_active(True)
            self._ctl_quiet = False
            return
        self._pick("fans", mode)
        self._ctl_act("Fans " + mode, lambda: hardware.set_fans(mode), "fans")

    def _wake_choice(self):
        wid = self._wake.get_active_id() or ""
        if wid == "none":
            return ("none",)
        if ":" in wid:
            kind, val = wid.split(":", 1)
            return (kind, val)
        return None

    def _sleep(self, what):
        from . import hardware
        wake = self._wake_choice() if hasattr(self, "_wake") else None
        if what == "now":
            if not self.confirm("Put the computer to sleep now?\n\nOpen sessions keep their place and carry on "
                                "when it wakes; anything mid-reply may be interrupted.", "Sleep now"):
                return
            self._ctl_act("Sleep", lambda: hardware.sleep_now(wake))
        elif what == "done":
            if hardware.sleep_tool():
                self._ctl_act("Sleep when sessions finish", lambda: hardware.sleep_when_done(wake))
            else:                                     # no sleep tool: this window watches
                self._watch_done = time.time()
                self._quiet_since = time.time()
                GLib.timeout_add_seconds(15, self._watch_sessions)
                self.say("  ⏳ Sleep when every session has been quiet for 10 minutes: watching")
                self._sleep_refresh()
        elif what == "screens":
            self._ctl_act("Screens off", hardware.screens_off)
        elif what == "cancel":
            if getattr(self, "_watch_done", None):
                self._watch_done = None
                self.say("  ✅ Sleep when sessions finish: cancelled")
            self._ctl_act("Cancel sleep", hardware.sleep_cancel)

    def _last_work(self):
        """When anything last worked: a Claude session busy now, or any open session (from any tool)
        writing to its conversation."""
        live, last = live_sessions(), 0.0
        for sid, v in live.items():
            if v.get("status") in WORKING:
                return time.time()
            s = self.by_id.get(sid)
            if s:
                try:
                    last = max(last, os.path.getmtime(s["path"]))
                except OSError:
                    pass
        return last

    def _watch_sessions(self):
        """Without a sleep tool: sleep once nothing has worked for 10 minutes (looked at again just
        before sleeping)."""
        from . import hardware
        if not getattr(self, "_watch_done", None):
            return False
        self._quiet_since = max(self._quiet_since or 0, self._last_work())
        if time.time() - self._quiet_since >= 600 and time.time() - self._last_work() >= 600:
            self._watch_done = None
            self.say("  💤 Every session has been quiet for 10 minutes: sleeping")
            try:
                subprocess.run(["notify-send", "-i", ICON, "Musterpoint",
                                "Every session has finished: the computer is going to sleep."], timeout=5)
            except (OSError, subprocess.SubprocessError):
                pass
            self._ctl_act("Sleep", lambda: hardware.sleep_now())
            return False
        return True

    # ---- Schedule: alarms (through the alarm tool in the settings) ---------------------------

    DAY_NAMES = (("mo", "Mo"), ("tu", "Tu"), ("we", "We"), ("th", "Th"), ("fr", "Fr"), ("sa", "Sa"), ("su", "Su"))

    def _fill_schedule(self):
        from . import hardware
        box = getattr(self, "_sched_box", None)
        if box is None or not hardware.alarm_tool():
            if box is not None:
                box.hide()
            return
        if getattr(self, "_sched_busy", False):
            return
        self._sched_busy, self._sched_at = True, time.time()

        def work():
            try:
                d = hardware.alarms()
            except Exception:
                d = None
            GLib.idle_add(lambda: (self._show_schedule(d), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _show_schedule(self, d):
        from . import hardware
        self._sched_busy = False
        box = self._sched_box
        for c in box.get_children():
            c.destroy()
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.get_style_context().add_class("sb-card")
        head = Gtk.Box(spacing=8)
        h = Gtk.Label(xalign=0)
        nxt = (d or {}).get("next")
        h.set_markup("<b>⏰ Schedule</b>  <small><span alpha='60%'>"
                     + (_esc(f"next: {nxt.get('label') or nxt.get('time')}" if isinstance(nxt, dict)
                             else f"next: {nxt}") if nxt else "no alarm due") + "</span></small>")
        head.pack_start(h, True, True, 0)
        if (d or {}).get("ringing"):
            stop = self._btn("Stop the alarm", "media-playback-stop-symbolic", "Stop whatever is ringing.",
                             lambda: self._ctl_act("Alarm stopped", hardware.alarm_stop), "destructive-action")
            head.pack_end(stop, False, False, 0)
        card.pack_start(head, False, False, 0)
        if d is None:
            l = Gtk.Label(xalign=0, label="The alarm tool didn't answer just now.")
            l.get_style_context().add_class("sb-dim")
            card.pack_start(l, False, False, 0)
        for a in (d or {}).get("alarms", []):
            if not isinstance(a, dict) or not a.get("id"):
                continue
            row = Gtk.Box(spacing=10)
            t = Gtk.Label(xalign=0)
            t.set_markup(f"<span size='large'><b>{_esc(str(a.get('time', '')))}</b></span>")
            row.pack_start(t, False, False, 0)
            days = a.get("days") or []
            when = ", ".join(n for k, n in self.DAY_NAMES if k in days) if days else (a.get("label") or "once")
            l = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
            l.set_markup(f"{_esc(when)}  <small><span alpha='60%'>"
                         f"{'🎵 music' if a.get('sound') == 'music' else '🔔 beep'}</span></small>")
            row.pack_start(l, True, True, 0)
            sw = Gtk.Switch(active=bool(a.get("enabled")), valign=Gtk.Align.CENTER)
            sw.set_tooltip_text("On or off (it stays in the list either way)")
            sw.connect("state-set", lambda _s, on, aid=a["id"]: (
                self._ctl_act("Alarm " + ("on" if on else "off"), lambda: hardware.alarm_set(aid, on=on),
                              after=self._fill_schedule), False)[1])
            row.pack_end(sw, False, False, 0)
            rm = self._btn(None, "user-trash-symbolic", "Delete this alarm",
                           lambda aid=a["id"]: self._ctl_act("Alarm deleted", lambda: hardware.alarm_rm(aid),
                                                             after=self._fill_schedule))
            rm.set_valign(Gtk.Align.CENTER)
            row.pack_end(rm, False, False, 0)
            card.pack_start(row, False, False, 0)
        add = WrapBox()
        hh = Gtk.SpinButton.new_with_range(0, 23, 1)
        mm = Gtk.SpinButton.new_with_range(0, 59, 5)
        hh.set_value(7)
        mm.set_value(30)
        for sp in (hh, mm):
            sp.set_wrap(True)
            sp.connect("output", lambda s_: (s_.set_text(f"{int(s_.get_value()):02d}"), True)[1])
        tbox = Gtk.Box(spacing=2)
        tbox.pack_start(hh, False, False, 0)
        tbox.pack_start(Gtk.Label(label=":"), False, False, 0)
        tbox.pack_start(mm, False, False, 0)
        add.pack_start(tbox)
        dayb = Gtk.Box()
        dayb.get_style_context().add_class("linked")
        picks = {}
        for k, n in self.DAY_NAMES:
            b = Gtk.ToggleButton(label=n)
            b.set_tooltip_text("No days picked: it rings once, the next time it is that time")
            dayb.add(b)
            picks[k] = b
        add.pack_start(dayb)
        snd = Gtk.ComboBoxText()
        snd.append("music", "🎵 music")
        snd.append("beep", "🔔 beep")
        snd.set_active_id("music")
        add.pack_start(snd)

        def go():
            time_ = f"{int(hh.get_value()):02d}:{int(mm.get_value()):02d}"
            days = [k for k, b in picks.items() if b.get_active()]
            sound = snd.get_active_id() or "music"
            self._ctl_act(f"Alarm {time_} added", lambda: hardware.alarm_add(time_, days, sound),
                          after=self._fill_schedule)
        add.pack_start(self._btn("Add alarm", "list-add-symbolic", "Add this alarm", go, "suggested-action"))
        card.pack_start(add, False, False, 0)
        box.pack_start(card, False, False, 0)
        box.show_all()

    WHO = {"session": "started by session", "job": "background job", "service": "your service",
           "app": "your program", "self": "Musterpoint", "system": "desktop"}

    def _mach_tile(self, m, k):
        g = m["gpu"] or {}
        if k == "cpu":
            v, sub = (f"{m['cpu']:.0f}%" if m["cpu"] is not None else "…"), f"{m['cores']} threads"
        elif k == "gpu":
            u = g.get("util") if g else m["igpu"]
            v = f"{u:.0f}%" if u is not None else "?"
            sub = (g.get("name") or "built-in graphics")[:28] + (f" · {g['power']:.0f} W" if g.get("power") else "")
        elif k == "vram":
            v, sub = self._gb(g.get("mem_used", 0)), f"of {self._gb(g.get('mem_total', 0))} graphics memory"
        elif k == "mem":
            v, sub = self._gb(m["mem_used"]), f"of {self._gb(m['mem_total'])} memory"
        else:
            v = f"{m['temp']:.0f}°C" if m["temp"] else "?"
            sub = "processor" + (f" · graphics {g['temp']:.0f}°C" if g.get("temp") else "")
        name = {"cpu": "PROCESSOR", "gpu": "GRAPHICS", "vram": "GRAPHICS MEMORY", "mem": "MEMORY",
                "temp": "TEMPERATURE"}[k]
        return (f"<small><span alpha='60%'>{name}</span></small>\n<span size='x-large'><b>{_esc(v)}</b></span>"
                f"\n<small>{_esc(sub)}</small>")

    def _mach_numbers(self, g):
        bits = [f"CPU {g['cpu']:.0f}%", self._gb(g["rss"])]
        if g["gpu"]:
            bits.append(f"graphics {self._gb(g['gpu'])}")
        up = time.time() - (time.clock_gettime(time.CLOCK_BOOTTIME) - g["started"] / os.sysconf("SC_CLK_TCK"))
        bits.append("running " + ago(up).replace(" ago", ""))
        return "<small>" + _esc(" · ".join(bits)) + "</small>"

    def _mach_icon(self, g):
        """A picture for each row: the program's own icon, the session's tool, or a sign for the kind."""
        size = 32
        theme = Gtk.IconTheme.get_default()
        if g["kind"] == "session" and g.get("owner") in self.by_id:
            pb = badge(agents.agent_of(self.by_id[g["owner"]]))
            if pb:
                return Gtk.Image.new_from_pixbuf(pb.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR))
        if g["kind"] == "self" and os.path.exists(ICON_FILE):
            return Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(ICON_FILE, size, size))
        names = []
        if g["kind"] == "app":
            m = re.match(r"app-(?:flatpak-)?(.+?)(?:-\d+)?\.scope$", g.get("unit") or "")
            if m:
                aid = m[1]
                names += [aid, aid.lower(), aid.split(".")[-1].lower()]
            exe = os.path.basename((g["procs"][0]["cmd"] or "").split(" ", 1)[0]) if g["procs"] else ""
            names += [exe, exe + "-browser", g["title"].lower(), g["title"].lower() + "-browser"]
        names += {"job": ["input-gaming-symbolic"] if g.get("game") else ["system-run-symbolic"],
                  "service": ["preferences-system-symbolic"], "session": ["utilities-terminal-symbolic"],
                  "system": ["computer-symbolic"]}.get(g["kind"], []) + ["application-x-executable"]
        for n in names:
            if n and theme.has_icon(n):
                return Gtk.Image.new_from_icon_name(n, Gtk.IconSize.DND)
        return Gtk.Image.new_from_icon_name("application-x-executable", Gtk.IconSize.DND)

    def _share(self, g):
        """[(label, percent of the whole machine, text)] for a row's small meters."""
        m = getattr(self, "_mach", None) or {}
        cores = m.get("cores") or 1
        out = [("CPU", min(100.0, g["cpu"] / cores), f"{g['cpu'] / cores:.0f}%"),
               ("Memory", 100 * g["rss"] / m["mem_total"] if m.get("mem_total") else 0, self._gb(g["rss"]))]
        vt = (m.get("gpu") or {}).get("mem_total")
        if vt:
            out.append(("Graphics", 100 * g["gpu"] / vt, self._gb(g["gpu"]) if g["gpu"] else "—"))
        return out

    def _mach_card(self, g):
        from . import machine
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=14, margin_end=14)
        card.get_style_context().add_class("sb-card")
        top = Gtk.Box(spacing=10)
        icon = self._mach_icon(g)
        icon.set_valign(Gtk.Align.CENTER)
        top.pack_start(icon, False, False, 0)
        t = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        who = self.WHO.get(g["kind"], "")
        if g["kind"] == "job" and g["owner"]:
            who = ("started by session" if g["how"].startswith("started it")
                   else "probably started by session (same folder)")
        owner = g["owner_title"] if g["kind"] != "session" else ""
        t.set_markup(("⏸ " if g["paused"] else "") + f"<b>{_esc(g['title'])}</b>\n<small><span alpha='60%'>"
                     f"{_esc(who)}{(' “' + _esc(owner[:60]) + '”') if owner else ''}"
                     f"{' · paused' if g['paused'] else ''}{' · game, never paused by Focus mode' if g.get('game') else ''}"
                     "</span></small>")
        top.pack_start(t, True, True, 0)
        meters = Gtk.Box(spacing=14)
        bars = []
        for label, pct, text in self._share(g):
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            l = Gtk.Label(xalign=0)
            l.set_markup(f"<small><span alpha='60%'>{label}</span> <b>{_esc(text)}</b></small>")
            bar = Gtk.LevelBar(min_value=0, max_value=100, value=max(0.0, min(100.0, pct)))
            bar.set_size_request(86, 6)
            col.pack_start(l, False, False, 0)
            col.pack_start(bar, False, False, 0)
            meters.pack_start(col, False, False, 0)
            bars.append((l, bar, label))
        meters.set_valign(Gtk.Align.CENTER)
        top.pack_start(meters, False, False, 0)
        self._mach_nums[g["key"]] = bars
        acts = Gtk.Box(spacing=6)                     # the same width on every row, so the meters line up
        acts.set_size_request(200, -1)
        top.pack_end(acts, False, False, 0)
        if g["kind"] not in ("system", "self"):
            if g["paused"]:
                b = self._btn("Resume", "media-playback-start-symbolic",
                              "Carry on from exactly where it was paused.", lambda k=g["key"]: self.machine_do(k, None))
            else:
                b = self._btn("Pause", "media-playback-pause-symbolic",
                              "Freeze it where it is, to free the processor and graphics card. It keeps its "
                              "memory, and Resume carries on from the same point.",
                              lambda g=g: self.machine_do(g["key"], g))
            b.set_valign(Gtk.Align.CENTER)
            acts.pack_end(b, False, False, 0)
        if g["owner"] and g["owner"] in self.by_id:
            s = self._btn("Session", "go-jump-symbolic", "Show the session that started it.",
                          lambda sid=g["owner"]: self.machine_show_session(sid))
            s.set_valign(Gtk.Align.CENTER)
            acts.pack_end(s, False, False, 0)
        card.pack_start(top, False, False, 0)
        if self.machine_adv:
            nums = Gtk.Label(xalign=0)
            nums.set_markup(self._mach_numbers(g))
            card.pack_start(nums, False, False, 0)
            ex = Gtk.Expander(label=f"{len(g['procs'])} program{'s' if len(g['procs']) != 1 else ''}"
                              + (f" · {g['unit']}" if g.get("unit") else ""))
            lst = Gtk.Label(xalign=0, selectable=True)
            lst.set_line_wrap(True)
            lst.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            lst.set_markup("<small><tt>" + "\n".join(
                _esc(f"{p['pid']:>7}  {p['cpu']:5.1f}%  {self._gb(p['rss']):>8}  "
                     f"{(self._gb(p['gpu']) if p['gpu'] else ''):>7}  {p['cmd'][:140] or p['comm']}")
                for p in g["procs"][:40]) + "</tt></small>")
            ex.add(lst)
            card.pack_start(ex, False, False, 0)
        return card

    def machine_do(self, key, g):
        """Pause (g given) or resume one group, using the newest reading of what it runs."""
        from . import machine
        title = g["title"] if g else key.split(":", 1)[-1]

        def work():
            try:
                if g:
                    now = next((x for x in self.machine_sample()["groups"] if x["key"] == key), None)
                    ok, msg = machine.pause(now) if now else (False, "it has finished")
                else:
                    ok, msg = machine.resume(key)
            except Exception as e:
                ok, msg = False, str(e)
            GLib.idle_add(lambda: (self.say(f"  {'⏸' if g and ok else '▶' if ok else '❌'} {title[:50]}: {msg}"),
                                   self._mach_redraw(), False)[2])
        threading.Thread(target=work, daemon=True).start()

    def _mach_redraw(self):
        self._mach_sig = None
        self.update_load()

    def machine_game(self, on, wait=False):
        """Focus mode on: pause every busy job sessions or services started; off: resume those.
        A job that can't be resumed stays on the list, and you're told."""
        from . import machine

        def work():
            held = machine.paused()
            if on:
                done = []
                for g in machine.game_mode_targets(self.machine_sample()):
                    ok, _msg = machine.pause(g)
                    if ok:
                        done.append(g["key"])
                held = machine.paused()
                held["_game"] = sorted(set(held.get("_game") or []) | set(done))
                machine._save_paused(held)
                msg = f"  🎯 Focus mode on: {len(done)} job{'s' if len(done) != 1 else ''} paused"
            else:
                keys, stuck = held.get("_game") or [], []
                for k in keys:
                    ok, why = machine.resume(k)
                    if not ok and k in machine.paused():
                        stuck.append(f"{k.split(':', 1)[-1]} ({why})")
                held = machine.paused()
                left = [k for k in keys if k in held]
                if left:
                    held["_game"] = left
                else:
                    held.pop("_game", None)
                machine._save_paused(held)
                msg = (f"  🎯 Focus mode off: {len(keys) - len(left)} of {len(keys)} resumed"
                       + (f"; still paused: {', '.join(stuck)}" if stuck else ""))
            GLib.idle_add(lambda: (self.say(msg), self._mach_redraw(), False)[2])
        if wait:
            work()
        else:
            threading.Thread(target=work, daemon=True).start()

    def machine_show_session(self, sid):
        for r in self.nav.get_children():
            if r.key == "all":
                self.nav.select_row(r)
        self.go_to(sid)

    # ---- Plans, limits and billing (on the Usage page) ----------------------------------

    def render_limits(self, ask=False):
        from . import limits
        box = getattr(self, "_limits_box", None)
        if box is None or getattr(self, "_limits_busy", False):
            return                                    # one reading at a time
        self._limits_busy = True
        for c in box.get_children():
            box.remove(c)
        l = Gtk.Label(xalign=0, margin_start=16, label="Reading your plans' limits…")
        l.get_style_context().add_class("sb-dim")
        box.pack_start(l, False, False, 0)
        box.show_all()

        def work():
            try:
                tools = limits.all_tools(list(self.sessions), ask_opencode=ask)
            except Exception as e:
                tools = e
            GLib.idle_add(lambda: (self._fill_limits(tools), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _fill_limits(self, tools):
        from . import limits
        self._limits_busy = False
        box = self._limits_box
        for c in box.get_children():
            box.remove(c)
        if isinstance(tools, Exception):
            e = Gtk.Label(xalign=0, margin_start=16, label=f"Couldn't read your limits: {tools}")
            box.pack_start(e, False, False, 0)
            box.show_all()
            return
        head = Gtk.Box(spacing=8, margin_start=16, margin_end=16)
        h = Gtk.Label(xalign=0)
        h.set_markup("<b>Plans, limits and billing</b> <small><span alpha='60%'>from each tool's own files, and "
                     "OpenCode's own local service (with its sign-in); Musterpoint never reads a password</span></small>")
        head.pack_start(h, True, True, 0)
        r = self._btn("Refresh", "view-refresh-symbolic", "Read every tool's limits again. OpenCode is asked "
                      "through its own local service, which this starts if it isn't running.",
                      lambda: self.render_limits(ask=True))
        head.pack_end(r, False, False, 0)
        box.pack_start(head, False, False, 0)
        for t in tools:
            box.pack_start(self._limits_card(t), False, False, 0)
        box.show_all()

    def _when(self, ts, with_day=True):
        if not ts:
            return "?"
        lt = time.localtime(ts)
        if time.strftime("%Y%m%d", lt) == time.strftime("%Y%m%d"):
            return "today " + time.strftime("%H:%M", lt)
        return time.strftime("%a %d %b %H:%M" if with_day else "%d %b", lt)

    def _limits_card(self, t):
        from . import limits
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=14, margin_end=14)
        card.get_style_context().add_class("sb-card")
        top = Gtk.Box(spacing=8)
        title = Gtk.Label(xalign=0)
        title.set_markup(f"<b>{_esc(t['name'])}</b>" + (f"  <small><span alpha='60%'>{_esc(t['plan'])} plan"
                                                         f"</span></small>" if t.get("plan") else ""))
        top.pack_start(title, True, True, 0)
        bill = Gtk.Label(xalign=1)
        if t.get("billing"):
            days = (dt_date.fromtimestamp(t["billing"]) - dt_date.today()).days
            bill.set_markup(("<small><b>Renews today</b> " if days <= 0 else
                             f"<small>Renews in <b>{days} day{'s' if days != 1 else ''}</b> ")
                            + f"({time.strftime('%a %d %b', time.localtime(t['billing']))})"
                            + ("" if t.get("billing_from") == "you" else " · from OpenCode") + "</small>")
        else:
            bill.set_markup("<small><span alpha='60%'>Billing day not set</span></small>")
        top.pack_start(bill, False, False, 0)
        sd = self._btn("Billing day…", None, "Type the day of the month your plan renews (on its billing page). "
                       "Musterpoint then counts down to it.", lambda tool=t["tool"]: self.ask_billing_day(tool))
        top.pack_start(sd, False, False, 0)
        if limits.BILLING_PAGES.get(t["tool"]):
            pg = self._btn("Billing page", "web-browser-symbolic", "Open this plan's billing page in your browser.",
                           lambda u=t.get("link") or limits.BILLING_PAGES[t["tool"]]: self.open_url(u))
            top.pack_start(pg, False, False, 0)
        card.pack_start(top, False, False, 0)
        if t["windows"]:
            meters = WrapBox()
            meters.set_max_children_per_line(6)
            for w in t["windows"]:                    # a round meter per window: used, and when it resets
                gauge = Gauge(w["name"] + (" · limit reached" if w.get("limited") else ""))
                gauge.set_size_request(150, 150)
                if w["percent"] is None:              # a new window: honest, not a guess
                    gauge.set(None, "new", "resets " + self._when(w["resets"]))
                    gauge.set_tooltip_text("A new window began since the last reading; its use isn't known until "
                                           f"you next use it. Resets {self._when(w['resets'])}.")
                else:
                    gauge.set(w["percent"], f"{w['percent']:.0f}%", "resets " + self._when(w["resets"]))
                    gauge.set_tooltip_text(f"{w['percent']:.0f}% used, resets {self._when(w['resets'])} "
                                           f"(as of {self._when(w['as_of'])})")
                meters.pack_start(gauge)
            card.pack_start(meters, False, False, 0)
        lines = list(t.get("notes") or [])
        if t["tool"] == "claude" and not t["windows"]:
            lines.append("Live weekly and 5-hour use: switch on Settings > Live Claude limits; they appear "
                         "after a session's next reply.")
        for h in t.get("hits", [])[:3]:
            k = h["kind"][0].lower() + h["kind"][1:] if not h["kind"].startswith(("Fable", "Opus", "Sonnet")) else h["kind"]
            lines.append(f"Hit the {k} on {self._when(h['at'])}"
                         + (f", reset {h['resets']}" if h["resets"] else ""))
        if t.get("credits"):
            lines.append(t["credits"].capitalize())
        for m in t.get("models", [])[:6]:
            name = m[0].split("/", 1)[-1]
            big = lambda n: f"{n / 1e6:.1f} M" if n >= 1e6 else f"{n / 1e3:.1f} k"
            lines.append(f"{name}: {big(m[1])} tokens" + (f" ({big(m[4])} of them cached)" if len(m) > 4 and m[4] else "")
                         + f", {m[3]} repl{'ies' if m[3] != 1 else 'y'}"
                         + (f", ${m[2]:.2f} recorded cost" if m[2] else ", no cost recorded") + " (last 7 days)")
        if t.get("models") and t.get("plan") == "Go":
            lines.append("On Go you pay the plan price; the recorded cost is what OpenCode noted for each reply.")
        for x in lines:
            l = Gtk.Label(xalign=0, label="• " + x)
            l.set_line_wrap(True)
            l.get_style_context().add_class("sb-dim")
            card.pack_start(l, False, False, 0)
        src = Gtk.Label(xalign=0)
        src.set_markup(f"<small><span alpha='50%'>From: {_esc(t['source'])}</span></small>")
        card.pack_start(src, False, False, 0)
        return card

    def ask_billing_day(self, tool):
        from . import limits
        d = Gtk.Dialog(title="Billing day", transient_for=self, modal=True, use_header_bar=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        d.add_button("Don't count down", 2)
        ok = d.add_button("Save", Gtk.ResponseType.OK)
        ok.get_style_context().add_class("suggested-action")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=16)
        l = Gtk.Label(xalign=0, label="Which day of the month does this plan renew? (It's on the plan's billing page.)")
        l.set_line_wrap(True)
        box.add(l)
        spin = Gtk.SpinButton.new_with_range(1, 31, 1)
        spin.set_value(limits.billing_day(tool) or 1)
        box.add(spin)
        d.get_content_area().add(box)
        d.show_all()
        r = d.run()
        day = int(spin.get_value())
        d.destroy()
        if r == Gtk.ResponseType.OK:
            problem = limits.set_billing_day(tool, day)
        elif r == 2:
            problem = limits.set_billing_day(tool, None)
        else:
            return
        if problem:
            self.say(f"  ❌ the billing day wasn't saved: {problem}")
        self.render_limits()

    def open_url(self, url):
        if not url.startswith("https://"):
            return
        try:
            Gtk.show_uri_on_window(self, url, Gdk.CURRENT_TIME)
        except GLib.Error as e:
            self.say(f"  ❌ couldn't open {url}: {e.message}")

    # ---- Usage ---------------------------------------------------------------------

    def build_usage(self):
        sw, self.usage_box = self._page(wide=True)
        return sw

    def render_usage(self):
        from . import search as srch
        for c in self.usage_box.get_children():
            self.usage_box.remove(c)
        days = srch.usage_by_day(30)
        t = Gtk.Label(xalign=0, margin_start=16, margin_end=16, margin_bottom=6)
        t.set_line_wrap(True)
        t.set_markup("<big><b>📊 Usage</b></big>\n<small><span alpha='60%'>Tokens are pieces of "
                     "words (about ¾ of a word each). <b>Written</b> = what Claude wrote; "
                     "<b>read</b> = what it read, mostly re-reading the conversation so far. "
                     "Counted from your own session files.</span></small>")
        self.usage_box.pack_start(t, False, False, 0)
        self._limits_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_bottom=8)
        self.usage_box.pack_start(self._limits_box, False, False, 0)
        self.render_limits()

        def tot(rows, n):
            cut = time.strftime("%Y-%m-%d", time.localtime(time.time() - (n - 1) * 86400))
            r = [x for x in rows if x[0] >= cut]
            return sum(x[2] for x in r), sum(x[1] + x[3] + x[4] for x in r)

        def fmt(n):
            return f"{n / 1e6:.1f} M" if n >= 1e6 else f"{n / 1e3:.0f} k"
        tiles = Gtk.Box(spacing=10, margin_start=14, margin_end=14, homogeneous=True)
        for label, n in (("Today", 1), ("Last 7 days", 7), ("Last 30 days", 30)):
            w_, r_ = tot(days, n)
            c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            c.get_style_context().add_class("sb-card")
            l1 = Gtk.Label(xalign=0)
            l1.set_markup(f"<small><span alpha='60%'>{label.upper()}</span></small>")
            l2 = Gtk.Label(xalign=0)
            l2.set_markup(f"<span size='xx-large'><b>{fmt(w_)}</b></span> <small>written</small>")
            l3 = Gtk.Label(xalign=0)
            l3.set_markup(f"<small>{fmt(r_)} read</small>")
            for l in (l1, l2, l3):
                c.pack_start(l, False, False, 0)
            tiles.pack_start(c, True, True, 0)
        self.usage_box.pack_start(tiles, False, False, 0)

        chart = Gtk.DrawingArea()
        chart.set_size_request(-1, 220)
        chart.connect("draw", self._draw_usage, days)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.get_style_context().add_class("sb-card")
        h = Gtk.Label(xalign=0)
        h.set_markup("<b>Tokens written per day</b> <small><span alpha='60%'>last 30 days</span></small>")
        card.pack_start(h, False, False, 4)
        card.pack_start(chart, True, True, 0)
        self.usage_box.pack_start(card, False, False, 0)

        per = srch.usage_by_session(7)
        top = sorted(per.items(), key=lambda kv: kv[1][1], reverse=True)[:10]
        rows = [f"{fmt(v[1])} written · {fmt(v[0] + v[2] + v[3])} read — "
                f"{self.by_id[k]['title'][:60] if k in self.by_id else k[:8]}" for k, v in top]
        self._section(self.usage_box, "Busiest sessions, last 7 days", rows, "🔥")
        self.usage_box.show_all()

    def _draw_usage(self, area, cr, days):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        by = {d[0]: d[2] for d in days}
        keys = [time.strftime("%Y-%m-%d", time.localtime(time.time() - i * 86400))
                for i in range(29, -1, -1)]
        vals = [by.get(k, 0) for k in keys]
        top = max(vals) or 1
        pad_b, pad_t = 22, 10
        bw = w / len(vals)
        fg = self.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        for i, v in enumerate(vals):
            bh = (h - pad_b - pad_t) * v / top
            cr.set_source_rgba(0.64, 0.44, 0.97, 0.85 if i == len(vals) - 1 else 0.6)
            cr.rectangle(i * bw + 2, h - pad_b - bh, bw - 4, bh)
            cr.fill()
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.6)
        cr.set_font_size(10)
        for i in (0, 7, 14, 21, 29):
            label = time.strftime("%d %b", time.strptime(keys[i], "%Y-%m-%d"))
            x = i * bw + 2
            tw = cr.text_extents(label).x_advance
            cr.move_to(min(x, w - tw - 2), h - 6)       # keep the last label inside
            cr.show_text(label)
        cr.move_to(4, pad_t + 8)
        cr.show_text(f"max {top / 1e3:.0f}k")

    # ---- the Needs-you page ------------------------------------------------------------

    def needs_count(self, st=None):
        st = st or load_state()
        n = sum(1 for k, v in self.live.items() if v["status"] == "waiting")
        for s in self.sessions:
            if not s["archived"]:
                n += len(waiting_items(s, st))
        return n

    def build_needs(self):
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.needs_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=8,
                                 margin_bottom=12)
        sw.add(self.needs_box)
        return sw

    def render_needs(self):
        for c in self.needs_box.get_children():
            c.destroy()                              # also stops a microphone inside it
        st = load_state()
        intro = Gtk.Label(xalign=0, margin_start=16, margin_end=16, margin_bottom=6)
        intro.set_line_wrap(True)
        intro.set_markup("<big><b>Needs you</b></big>\n<small>Sessions asking you something "
                         "right now, then every unanswered question your local model found in "
                         "the summaries. Type an answer, or press “I did it” and the session "
                         "looks for proof. Either is sent when the session is open and free."
                         "</small>")
        self.needs_box.pack_start(intro, False, False, 0)
        if self.needs_note:
            card = Gtk.Box(spacing=8)
            card.get_style_context().add_class("sb-card")
            n = Gtk.Label(xalign=0, label=self.needs_note)
            n.set_line_wrap(True)
            card.pack_start(n, True, True, 0)
            self.needs_box.pack_start(card, False, False, 0)
        any_ = self.render_claims(st)
        found = family.waiting(self.sessions, st)
        if found:
            card = Gtk.Box(spacing=8)
            card.get_style_context().add_class("sb-card")
            l = Gtk.Label(xalign=0)
            l.set_line_wrap(True)
            l.set_markup(f"<b>🌳 {len(found)} possible family link{'s' if len(found) != 1 else ''}</b>\n"
                         "<small>Sessions that look like they continue older ones</small>")
            card.pack_start(l, True, True, 0)
            card.pack_end(self._btn("Review…", None, "Say yes or no to each",
                                    lambda: self.show_suggestions(family.waiting(self.sessions))),
                          False, False, 0)
            self.needs_box.pack_start(card, False, False, 0)
            any_ = True
        for sid, lv in sorted(self.live.items()):
            if lv["status"] != "waiting":
                continue
            s = self.by_id.get(sid, {"id": sid, "title": lv["name"]})
            card = self._card(s, now=True)
            p = None
            if "permission" in (lv.get("waitingFor") or ""):
                try:
                    p = prompts.read(sid, lv, s.get("path", ""))
                except Exception:
                    p = None
            if p:
                card.pack_start(self.perm_widget(sid, lv, p, lambda ok, msg: self.render_needs(),
                                                 path=s.get("path", "")), False, False, 0)
                if not p["can_allow"] and not getattr(self, "_needs_again", False):
                    self._needs_again = True          # Claude writes the step down a moment after asking
                    GLib.timeout_add(2500, lambda: (setattr(self, "_needs_again", False),
                                                    self.view_key == "needs" and self.render_needs(), False)[2])
            else:
                l = Gtk.Label(xalign=0, label="Asking you right now — "
                              + ("a question" if lv.get("waitingFor") == "input needed"
                                 else (lv.get("waitingFor") or "waiting for you"))
                              + ("" if core_pane(lv) else ". Answer it in its window."))
                card.pack_start(l, False, False, 0)
            self.needs_box.pack_start(card, False, False, 0)
            any_ = True
        for s in sorted(self.sessions, key=lambda x: x["mtime"], reverse=True):
            items = waiting_items(s, st) if not s["archived"] else []
            if not items:
                continue
            card = self._card(s)
            for it in items:
                row = Gtk.Box(spacing=8)
                l = Gtk.Label(xalign=0, label="• " + it)
                l.set_line_wrap(True)
                l.set_selectable(True)
                row.pack_start(l, True, True, 0)
                b = self._btn(None, "window-close-symbolic", "Not needed: hide it. Nothing is "
                              "sent or checked", lambda s=s, it=it: self.dismiss(s, it))
                row.pack_end(b, False, False, 0)
                if TODO_FILE:
                    b = self._btn("Add to my to-do list", None, "Moves it to your to-do list. "
                                  "Nothing is sent to the session",
                                  lambda s=s, it=it: self.send_todo(s, it))
                    row.pack_end(b, False, False, 0)
                card.pack_start(row, False, False, 0)
                card.pack_start(self._answer_row(s, it), False, False, 0)
            self.needs_box.pack_start(card, False, False, 0)
            any_ = True
        if TODO_FILE:
            any_ = self.render_todo() or any_
        if not any_:
            none = not any(os.path.exists(summary_path(s["id"])) for s in self.sessions)
            l = Gtk.Label(label="Nothing is waiting on you. 🎉" if not none else
                          "No open session is asking you anything. 🎉\n\nTo also find unanswered "
                          "questions in older sessions, set up a local model (see the README).", margin=40)
            l.set_line_wrap(True)
            l.get_style_context().add_class("sb-dim")
            self.needs_box.pack_start(l, False, False, 0)
        self.needs_box.show_all()

    # ---- permission questions ("Do you want to proceed?") ------------------------------

    def perm_widget(self, sid, lv, p, done=None, path=""):
        """A session's permission question, with Allow once / Deny / Terminal."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.get_style_context().add_class("sb-perm")
        h = Gtk.Label(xalign=0)
        h.set_line_wrap(True)
        h.set_markup(f"🔐 <b>Asks permission: {_esc(p['kind'] or 'a step')}</b>"
                     + (f"\n{_esc(p['title'])}" if p["title"] else ""))
        box.pack_start(h, False, False, 0)
        if p["text"]:
            d = Gtk.Label(xalign=0, yalign=0, selectable=True)
            d.set_line_wrap(True)
            d.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            d.set_markup(f"<tt>{_esc(p['text'])}</tt>")         # all of it, from Claude's own record
            sw = Gtk.ScrolledWindow()
            sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            sw.set_max_content_height(150)
            sw.set_propagate_natural_height(True)
            sw.add(d)
            sw.get_style_context().add_class("sb-textbox")
            box.pack_start(sw, False, False, 0)
        row = Gtk.Box(spacing=6)
        q = Gtk.Label(xalign=0)
        q.set_line_wrap(True)
        q.set_markup(f"<small>{_esc(p['question'])} Allow once = “{_esc(p['choices'][0][1])}”. Other choices "
                     "(always allow, auto mode) are in its window."
                     + (f"\n⚠ Allow isn't offered here: {_esc(p['why_not'])}." if not p["can_allow"] else "")
                     + "</small>")
        row.pack_start(q, True, True, 0)

        def go(allow):
            for b in btns:
                b.set_sensitive(False)

            def work():
                try:
                    ok, msg = prompts.answer(sid, lv, path, allow, p["seen"])
                except Exception as e:
                    ok, msg = False, str(e)
                t = self.by_id.get(sid, {}).get("title", sid[:8])[:50]
                GLib.idle_add(lambda: (self.say(f"  {'✅' if ok else '❌'} {t}: {msg}"),
                                       done and done(ok, msg), False)[2])
            threading.Thread(target=work, daemon=True).start()
        btns = [self._btn("Allow once", "object-select-symbolic", "Say yes to this one step (choice 1). "
                          "Musterpoint checks first that the session is still asking exactly this.",
                          lambda: go(True), "suggested-action"),
                self._btn("Deny", "process-stop-symbolic", "Say no (like pressing Esc): Claude stops this "
                          "step and asks you what to do instead.", lambda: go(False)),
                self._btn("Terminal", "utilities-terminal-symbolic", "Answer in its own window, for the "
                          "other choices.", lambda: self.raise_one(sid))]
        btns[0].set_sensitive(p["can_allow"])
        for b in reversed(btns):
            b.set_valign(Gtk.Align.CENTER)
            row.pack_end(b, False, False, 0)
        box.pack_start(row, False, False, 0)
        return box

    # ---- answers and "I did it" --------------------------------------------------------

    def _answer_row(self, s, it):
        row = Gtk.Box(spacing=6, margin_start=12, margin_bottom=4)
        e = Gtk.Entry(placeholder_text="Your answer (sent to the session)", hexpand=True)
        self._draft(e, (s["id"], it))
        e.connect("activate", lambda e: e.get_text().strip()
                  and self.claim(s, it, "answer", e))
        row.pack_start(e, True, True, 0)
        self._mic(row, e)
        row.pack_start(self._btn("Send answer", "mail-send-symbolic", "Send this answer to the session",
                       lambda: self.claim(s, it, "answer", e) if e.get_text().strip()
                       else self.say("Type an answer first.")), False, False, 0)
        row.pack_start(self._btn("I did it", "object-select-symbolic", "The session looks for "
                       "proof. Anything typed in the box goes with it",
                       lambda: self.claim(s, it, "did", e)), False, False, 0)
        return row

    def claim(self, s, it, how, entry):
        claims.add(s["id"], it, how, entry.get_text())
        entry.set_text("")
        t = s["title"][:50]
        self.note((f"✉ Your answer to “{it[:70]}” " if how == "answer" else
                   f"🔎 “{it[:70]}” will be checked: the question ") + (
            f"goes to “{t}” as soon as it is free. " if s["id"] in self.live else
            f"waits until you open “{t}”. ") + "Follow it in the box below.")
        self.say(f"  {'✉ answer' if how == 'answer' else '🔎 to be checked'}: {it[:60]}"
                 + ("" if s["id"] in self.live else " (waits until that session is open)"))
        self.after_claim()

    def after_claim(self, mine=True):
        if not (self.mic_active() if mine else self.typing_answer()):
            self.render_needs()
        self._nav_sig = None
        self.rebuild_nav()

    CLAIM_WORDS = {"queued": "⏳ waiting for its session to be open and free",
                   "sending": "✉ being sent", "asked": "🔎 sent, no reply yet", "received": "✅ answer received",
                   "confirmed": "✅ session checked it", "cannot_check": "❔ can't be checked",
                   "my_word": "✋ marked done by you", "not_done": "❌ not done"}

    def render_claims(self, st):
        busy = claims.OPEN + ("not_done",)           # what still needs something comes first
        rows = sorted(st["claims"].items(), key=lambda kv: (kv[1]["state"] not in busy,
                                                            -kv[1]["when"]))[:60]
        if not rows:
            return False
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.get_style_context().add_class("sb-card")
        h = Gtk.Label(xalign=0)
        h.set_markup("<b>Answered and being checked</b>")
        card.pack_start(h, False, False, 0)
        for cid, c in rows:
            row = Gtk.Box(spacing=6)
            l = Gtk.Label(xalign=0)
            l.set_line_wrap(True)
            l.set_selectable(True)
            t = ("your to-do list" if c["sid"] == claims.TODO
                 else self.by_id.get(c["sid"], {}).get("title", c["sid"][:8]))
            l.set_markup(f"{self.CLAIM_WORDS.get(c['state'], '')}: {_esc(c['item'])}"
                         + (f"\n<small>You: {_esc(c['text'])}</small>" if c["text"] else "")
                         + (f"\n<small>Waiting because {_esc(c['why'])}</small>"
                            if c["state"] == "queued" and c.get("why") else "")
                         + (f"\n<small>Session says: {_esc(c['evidence'])}</small>"
                            if c["evidence"] else "")
                         + self.second_markup(c)
                         + f"\n<small><span alpha='60%'>{_esc(t[:60])}</span></small>")
            row.pack_start(l, True, True, 0)
            if claims.can_second(c):
                row.pack_end(self._btn("Second opinion…", None, "A fresh session checks it without "
                             "being told the first result",
                             lambda cid=cid, c=c: self.on_second(cid, c)), False, False, 0)
            if c["state"] in claims.OPEN + ("not_done",):
                row.pack_end(self._btn("Undo" if c["state"] == "queued" else "Stop tracking", None,
                             "Put it back on your list. A message already sent can't be taken back",
                             lambda cid=cid: (claims.forget(cid), self.after_claim())),
                             False, False, 0)
            if c["how"] == "did" and c["state"] in ("queued", "asked", "cannot_check"):
                row.pack_end(self._btn("Mark as done by me", None, "Stop checking; keep it "
                             "marked as done by you", lambda cid=cid: (claims.my_word(cid),
                                                           self.after_claim())), False, False, 0)
            if c["state"] in ("received", "confirmed", "cannot_check", "my_word"):
                row.pack_end(self._btn("Clear", None, "Remove from this list",
                             lambda cid=cid, c=c: (self.by_id.get(c["sid"]) and update_state(
                                 lambda st: st["dismissed"].setdefault(c["sid"], []).append(
                                     c["item"])), claims.forget(cid), self.after_claim())),
                             False, False, 0)
            card.pack_start(row, False, False, 0)
        self.needs_box.pack_start(card, False, False, 0)
        return True

    def second_markup(self, c):
        two = c.get("second")
        if not two:
            return ""
        word = {"asked": "🔎 being checked", "confirmed": "✅ agrees it's done",
                "not_done": "❌ not done", "cannot_check": "❔ can't tell"}.get(two["state"], "")
        return f"\n<small>Second opinion: {word}" + (
            f": {_esc(two['evidence'])}" if two["evidence"] else "") + "</small>"

    def on_second(self, cid, c):
        s = self.by_id.get(c["sid"])
        if not s:
            self.say("That session's conversation can't be found.")
            return
        if not self.confirm("Open a fresh Claude session to check this?\n\n"
                            f"<b>{_esc(c['item'][:200])}</b>\n\nIt isn't told the first result, and "
                            "it is told to change nothing. It uses some of your Claude allowance. "
                            "It is a stronger check, but still not proof.", "Check"):
            return
        r = claims.ask_second(cid, s["path"], s.get("cwd") or HOME)
        if r is None:
            return
        cwd = s.get("cwd") if s.get("cwd") and os.path.isdir(s["cwd"]) else HOME
        ok, why = start_session({"cwd": cwd, "name": "Second opinion", "remote": remote_default(),
                                 "message": r[1]})
        if not ok:
            claims.drop_second(cid)
        self.say(f"  {'🔎' if ok else '❌'} second opinion on {c['item'][:50]} — {why}")
        self.after_claim()

    def check_claims(self, live):
        changed = False
        for cid, c, v, ev in claims.collect_second():
            changed = True
            self.say(f"  Second opinion, {v.replace('_', ' ')}: {c['item'][:50]} — {ev[:90]}")
        for cid, c, v, ev in claims.collect():
            changed = True
            if c["sid"] == claims.TODO:
                self.todo_verdict(c, v, ev)
            self.say(f"  {self.CLAIM_WORDS[v]}: {c['item'][:60]} — {ev[:90]}")
        if not getattr(self, "_claims_busy", False) and any(
                c["state"] in ("queued", "sending") for c in claims.all_claims().values()):
            self._claims_busy = True

            def work():
                try:
                    for sid, n in claims.deliver(live, handover.type_into):
                        GLib.idle_add(self.say, f"  ✉ sent {n} to "
                                      f"{self.by_id.get(sid, {}).get('title', sid[:8])[:50]}")
                        GLib.idle_add(self.after_claim, False)
                finally:
                    self._claims_busy = False
            threading.Thread(target=work, daemon=True).start()
        if changed:
            self.after_claim(False)

    # ---- safe to retire? -----------------------------------------------------------------

    def on_retire(self):
        ids = [i for i in self.selected_ids() if i in self.by_id]
        if len(ids) != 1:
            return
        s = self.by_id[ids[0]]
        self.say(f"🧹 checking {s['title'][:50]}…")

        def work():
            try:
                r = retire.check(s, self.sessions, live_sessions())
            except Exception as e:
                GLib.idle_add(self.say, f"  ❌ couldn't check: {e}")
                return
            GLib.idle_add(lambda: (self.show_retire(s, r), False)[1])    # once, not forever
        threading.Thread(target=work, daemon=True).start()

    RETIRE_WORDS = {"clear": "✅ No problems found in these checks", "not yet": "❌ Not yet",
                    "look first": "❔ Look at these first"}

    def show_retire(self, s, r):
        d = Gtk.Dialog(title="Safe to retire?", transient_for=self, modal=False,
                       use_header_bar=True)
        d.set_default_size(580, 460)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=16)
        h = Gtk.Label(xalign=0)
        h.set_line_wrap(True)
        h.set_markup(f"<big><b>{self.RETIRE_WORDS[r['verdict']]}</b></big>\n{_esc(s['title'])}")
        box.pack_start(h, False, False, 0)
        for mark in ("no", "?", "ok"):
            for m, t in r["facts"]:
                if m != mark:
                    continue
                l = Gtk.Label(xalign=0, label={"no": "❌ ", "?": "❔ ", "ok": "✅ "}[m] + t)
                l.set_line_wrap(True)
                l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
                l.set_selectable(True)
                box.pack_start(l, False, False, 0)
        n = Gtk.Label(xalign=0, label="These are facts, not a promise: ideas that exist only in the "
                      "conversation, and files made by commands, can't be spotted. Archiving keeps everything; the Bin "
                      f"deletes it after {BIN_DAYS} days. Nothing has been changed.")
        n.set_line_wrap(True)
        n.get_style_context().add_class("sb-dim")
        box.pack_start(n, False, False, 6)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.add(box)
        d.get_content_area().pack_start(sw, True, True, 0)
        d.show_all()
        return d

    # ---- suggested next message ----------------------------------------------------------

    def on_next(self):
        ids = [i for i in self.selected_ids() if i in self.by_id]
        if len(ids) != 1 or ids[0] not in self.live:
            self.say("Select one OPEN session (● open) first.")
            return
        s = self.by_id[ids[0]]
        opts = nextmsg.suggest(s, self.live[s["id"]])
        d = Gtk.Dialog(title="Next message", transient_for=self, modal=True, use_header_bar=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        d.add_button("Send", Gtk.ResponseType.OK).get_style_context().add_class(
            "suggested-action")
        d.set_default_size(620, 380)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=16)
        l = Gtk.Label(xalign=0, label=f"To: {s['title'][:80]}\nPick one, change it as you like, "
                                      "then Send. Nothing is sent by itself.")
        l.set_line_wrap(True)
        box.pack_start(l, False, False, 0)
        tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=8, right_margin=8,
                          top_margin=8, bottom_margin=8)
        pick = Gtk.ComboBoxText()
        for name, _t in opts:
            pick.append_text(name)
        pick.connect("changed", lambda c: (
            tv.get_buffer().set_text(opts[c.get_active()][1]
                                     or "Press Send to start Hand over and continue."),
            tv.set_sensitive(opts[c.get_active()][1] is not None)))
        pick.set_active(0)
        box.pack_start(pick, False, False, 0)
        sw = Gtk.ScrolledWindow()
        sw.add(tv)
        box.pack_start(sw, True, True, 0)
        mrow = Gtk.Box(spacing=6)
        self._mic(mrow, tv)
        box.pack_start(mrow, False, False, 0)
        d.get_content_area().pack_start(box, True, True, 0)
        d.show_all()
        ok = d.run() == Gtk.ResponseType.OK
        b = tv.get_buffer()
        text = b.get_text(b.get_start_iter(), b.get_end_iter(), False).strip()
        hand = opts[pick.get_active()][1] is None
        d.destroy()
        if ok and hand:
            self.on_handover()
        elif ok and text:
            self.send_to([s["id"]], text)

    # ---- Answers inbox: the to-do file -------------------------------------------------

    def render_todo(self):
        """Open items from the to-do file, grouped by what they ask of you, and the
        answered ones still to be checked. Returns True if there were any."""
        items = todo.load(TODO_FILE)
        check = [i for i in items if i["unchecked"]]
        groups = [(k, [i for i in items if not i["done"] and i["kind"] == k])
                  for k, _w in todo.KINDS]
        if check:
            groups.append(("Answered: check it's really done", check))
        shown = False
        for name, its in groups:
            if not its:
                continue
            shown = True
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            card.get_style_context().add_class("sb-card")
            ex = Gtk.Expander(use_markup=True, label=f"<b>{_esc(name)}</b>  ({len(its)})")
            ex.sb_name = name
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=6)
            ex.add(box)
            ex.connect("notify::expanded", self._fill_todo, box, its)
            card.pack_start(ex, False, False, 0)
            self.needs_box.pack_start(card, False, False, 0)
            ex.set_expanded(name in self.todo_open)
        return shown

    def _fill_todo(self, ex, _p, box, its):
        (self.todo_open.add if ex.get_expanded() else self.todo_open.discard)(ex.sb_name)
        if not ex.get_expanded() or box.get_children():
            return
        sec = None
        if its[0]["unchecked"]:
            box.pack_start(self._btn("Check these with Claude…", "system-search-symbolic",
                           "Opens a new session that looks for proof of each one",
                           lambda: self.check_todo(its)), False, False, 0)
        for it in its:
            if it["section"] != sec:
                sec = it["section"]
                h = Gtk.Label(xalign=0, margin_top=6)
                h.set_line_wrap(True)
                h.set_markup(f"<small><b>{_esc(sec[:140])}</b></small>")
                box.pack_start(h, False, False, 0)
            box.pack_start(self._todo_row(it), False, False, 0)
        box.show_all()

    def _draft(self, e, key):
        """Keep what is typed in e across redraws."""
        e.set_text(self.drafts.get(key, ""))
        e.connect("changed", lambda e: self.drafts.__setitem__(key, e.get_text())
                  if e.get_text() else self.drafts.pop(key, None))

    def mic_active(self):
        def on(w):
            return (hasattr(w, "sb_active") and w.sb_active()) or (
                isinstance(w, Gtk.Container) and any(on(c) for c in w.get_children()))
        return on(self.needs_box)

    @staticmethod
    def textbox(widget):
        """Make a multi-line typing box look like one: a border and its own shade, in every theme."""
        if not isinstance(widget, Gtk.TextView):
            return

        def mark(*_):
            p = widget.get_parent()
            target = p if isinstance(p, Gtk.ScrolledWindow) else widget
            target.get_style_context().add_class("sb-textbox")
        if widget.get_parent():
            mark()
        else:
            widget.connect("parent-set", mark)

    def _mic(self, row, widget):
        self.textbox(widget)
        b = mic.button(widget, self.say)
        if b:
            row.pack_start(b, False, False, 0)
        return b

    def typing_answer(self):
        """True while any answer box holds text: a redraw would wipe it."""
        def has_text(w):
            if isinstance(w, Gtk.Entry):
                return bool(w.get_text())
            if hasattr(w, "sb_active") and w.sb_active():
                return True                             # speaking into a box
            return isinstance(w, Gtk.Container) and any(has_text(c) for c in w.get_children())
        f = self.get_focus()                          # you have just clicked into an empty box
        return has_text(self.needs_box) or isinstance(f, Gtk.Entry) and f.is_ancestor(self.needs_box)

    def _todo_row(self, it):
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        l = Gtk.Label(xalign=0, label=it["text"].replace("**", ""))
        l.set_line_wrap(True)
        l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        l.set_selectable(True)
        v.pack_start(l, False, False, 0)
        row = Gtk.Box(spacing=6)
        if it["unchecked"]:
            if any(c["sid"] == claims.TODO and c["item"] == it["raw"] and c["state"] == "asked"
                   for c in claims.all_claims().values()):
                l2 = Gtk.Label(label="🔎 being checked")
                l2.get_style_context().add_class("sb-dim")
                row.pack_start(l2, False, False, 0)
            row.pack_start(self._btn("Mark as done by me", None, "It can't be checked, or needn't be",
                           lambda: self.todo_do(todo.my_word, it, "marked done by you")),
                           False, False, 0)
            row.pack_start(self._btn("Not done: reopen", "edit-undo-symbolic", "",
                           lambda: self.todo_do(todo.reopen, it, "reopened")), False, False, 0)
        else:
            if it["default"]:
                d = it["default"]
                row.pack_start(self._btn(f"Take default: {d[:40]}", "go-next-symbolic", d,
                               lambda: self.todo_do(todo.answer, it, "default taken",
                                                    "default, " + d)), False, False, 0)
            e = Gtk.Entry(placeholder_text="Your answer (saved in your to-do list)", hexpand=True)
            self._draft(e, ("todo", it["section"], it["raw"]))
            e.connect("activate", lambda e: e.get_text().strip() and self.todo_do(
                todo.answer, it, "answered", e.get_text()))
            row.pack_start(e, True, True, 0)
            self._mic(row, e)
            row.pack_start(self._btn("Save answer", "document-save-symbolic", "Save it in your "
                           "to-do list. It is not sent to a session",
                           lambda: self.todo_do(todo.answer, it, "answer saved", e.get_text())
                           if e.get_text().strip() else self.say("Type an answer first.")),
                           False, False, 0)
            row.pack_start(self._btn("I did it", "object-select-symbolic", "Tick it; Claude can "
                           "check it later. Anything typed is kept with it",
                           lambda: self.todo_do(todo.answer, it, "ticked",
                                                e.get_text().strip() or "done")), False, False, 0)
        v.pack_start(row, False, False, 0)
        return v

    def check_todo(self, its):
        busy = {c["item"] for c in claims.all_claims().values()
                if c["sid"] == claims.TODO and c["state"] == "asked"}
        its = [i for i in its if i["raw"] not in busy][:20]
        if not its:
            self.say("All of these are already being checked.")
            return
        if not self.confirm(f"Open a new Claude session to look for proof of {len(its)} "
                            f"item{'s' if len(its) != 1 else ''}?\n\nIt is told to change "
                            "nothing. It uses some of your Claude allowance.", "Check"):
            return
        ids, msg = claims.ask_about_todo(its)
        ok, why = start_session({"cwd": HOME, "name": "Check my to-do answers", "remote": remote_default(),
                                 "message": msg})
        if not ok:
            for i in ids:
                claims.forget(i)
        self.say(f"  {'🔎' if ok else '❌'} checking {len(its)} answered items — {why}")
        self.render_needs()

    def todo_verdict(self, c, v, ev):
        """Write a to-do check's result into the file."""
        it = next((i for i in todo.load(TODO_FILE) if i["raw"] == c["item"]
                   and i["section"] == c.get("section", i["section"])), None)
        if it is None:
            self.say(f"  ⚠ that to-do line has changed since: {c['item'][:60]}")
            return
        if v == "confirmed":
            self.todo_do(todo.checked, it, "confirmed", ev)
        elif v == "not_done":
            self.todo_do(todo.reopen, it, "not done, reopened", ev)

    def todo_do(self, fn, it, word, *args):
        try:
            fn(TODO_FILE, it, *args)
            name = it["text"].replace("**", "")[:70]
            where = short_dir(TODO_FILE)
            self.note({
                todo.answer: f"💾 “{name}” is ticked in {where} with your answer. No session was told. "
                + ("" if it["kind"] == "Decide" else "It is now under “Answered: check it's really "
                   "done”, at the bottom of this page."),
                todo.checked: f"✅ Checked: “{name}”. Written in {where}.",
                todo.my_word: f"✋ Marked done by you: “{name}”, in {where}.",
                todo.reopen: f"↩ “{name}” is open again in {where}."}.get(fn, word))
            self.say(f"  ✓ {word}: {it['text'][:70]}")
            self.drafts.pop(("todo", it["section"], it["raw"]), None)
        except (todo.Changed, OSError) as e:
            self.say(f"  ⚠ not saved: {e}")
            self.note(f"⚠ Not saved: {e}. What you typed is kept.")
        if not self.mic_active():                    # drafts survive a redraw; speech wouldn't
            self.render_needs()
        self._nav_sig = None
        self.rebuild_nav()

    def _card(self, s, now=False):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.get_style_context().add_class("sb-card")
        if now:
            card.get_style_context().add_class("sb-needsnow")
        top = Gtk.Box(spacing=8)
        t = Gtk.Label(xalign=0)
        t.set_markup(f"<b>{_esc(s['title'][:80])}</b>  <small><span alpha='60%'>"
                     f"{_esc(ago(s['mtime'])) if s.get('mtime') else ''}</span></small>")
        t.set_ellipsize(Pango.EllipsizeMode.END)
        top.pack_start(t, True, True, 0)
        open_ = s["id"] in self.live
        top.pack_end(self._btn("Show" if open_ else "Open", "media-playback-start-symbolic", "",
                               lambda s=s: (self.raise_one(s["id"]) if s["id"] in live_sessions()
                                            else self.launch([s["id"]]))), False, False, 0)
        card.pack_start(top, False, False, 0)
        return card

    def note(self, text):
        """Say at the top of Needs you what the last button did and what happens next."""
        self.needs_note = text

    def dismiss(self, s, item, note=""):
        update_state(lambda st: st["dismissed"].setdefault(s["id"], []).append(item))
        self.note(note or f"Hidden: “{item[:80]}”. Nothing was sent or checked.")
        self.say(f"  ✓ ticked off: {item[:70]}")
        self.render_needs()
        self._nav_sig = None
        self.rebuild_nav()

    def send_todo(self, s, item):
        msg = add_to_todo(s["title"], item)
        self.say(f"  📨 {item[:60]} — {msg}")
        if "to-do list" not in msg or not msg.startswith(("added", "already")):
            self.note(f"⚠ {item[:80]}: {msg}. It is still here.")
            self.render_needs()
            return
        self.dismiss(s, item, f"📨 “{item[:80]}” is {'now' if msg.startswith('added') else 'already'} on "
                     f"your to-do list ({short_dir(TODO_FILE)}). You'll find it further down this page, "
                     f"under {todo.kind_of(item)}. Nothing was sent to the session.")

    def build_list(self):
        self.store = Gtk.ListStore(str, bool, str, str, str, str, str, float, float, str, str,
                                   GdkPixbuf.Pixbuf)
        self.filter = self.store.filter_new()
        self.filter.set_visible_func(self.visible)
        # Click a column header to sort by it; click again to reverse.
        self.sort = Gtk.TreeModelSort(model=self.filter)
        for c in (C_TITLE, C_DIR, C_STATUS):
            self.sort.set_sort_func(c, self.fam_sort(self.status_sort if c == C_STATUS else _text_sort(c)), None)
        self._fam_time = self.fam_sort(self._time_only)
        self.sort.set_sort_func(C_MTIME, self.time_sort, None)
        self.sort.set_sort_func(C_BYTES, self.fam_sort(self._bytes_sort), None)
        try:
            self.sort.set_sort_column_id(int(self.ui["col"]), Gtk.SortType(int(self.ui["order"])))
        except (KeyError, ValueError, TypeError):
            self.sort.set_sort_column_id(C_MTIME, Gtk.SortType.DESCENDING)
        self.sort.connect("sort-column-changed", lambda *_: self.save_ui())

        self.view = Gtk.TreeView(model=self.sort)
        self.view.set_enable_search(False)
        self.view.set_rubber_banding(True)
        sel = self.view.get_selection()
        sel.set_mode(Gtk.SelectionMode.MULTIPLE)
        sel.connect("changed", lambda *_: self.show_details())
        self.view.connect("row-activated", self.on_double_click)
        self.view.connect("key-press-event", self.on_key)
        self.view.connect("button-press-event", self.on_list_click)

        # which tool each session belongs to (shown when there is more than one)
        self.icon_col = Gtk.TreeViewColumn("", Gtk.CellRendererPixbuf(xpad=6), pixbuf=C_ICON)
        self.icon_col.sb_name = "Tool"
        self.icon_col.set_visible(False)
        self.view.append_column(self.icon_col)

        # (header, shown, markup?, sorted by, width, expand)
        for name, col_i, markup, sort_i, width, expand in (
                ("Status", C_STATUS_MK, True, C_STATUS, 110, False),
                ("Session", C_TITLE_MK, True, C_TITLE, 360, True),
                ("Folder", C_DIR, False, C_DIR, 200, False),
                ("Last active", C_WHEN, False, C_MTIME, 100, False),
                ("Size", C_SIZE, True, C_BYTES, 104, False)):
            cell = Gtk.CellRendererText(ypad=DENSITY[self.density]["ypad"], xpad=6)
            self._cells.append(cell)
            if col_i in (C_TITLE_MK, C_DIR):
                cell.set_property("ellipsize", Pango.EllipsizeMode.END)
            if col_i in (C_WHEN, C_SIZE, C_DIR):
                cell.set_property("foreground-rgba", None)
            col = Gtk.TreeViewColumn(name, cell, **{"markup" if markup else "text": col_i})
            if markup:
                col.set_cell_data_func(cell, self.draw_cell, col_i)
            col.set_sort_column_id(sort_i)
            col.set_clickable(True)
            col.set_resizable(True)
            col.set_min_width(width)
            col.set_expand(expand)
            col.sb_name = name
            if name == "Session":
                self.title_col = col
            if name == "Size":
                self.size_col = col
                self.name_size_col()
            w = (self.ui.get("colw") or {}).get(name)
            if w and not expand:
                col.set_fixed_width(int(w))          # the width you dragged it to last time
            col.set_visible(name == "Session" or name not in (self.ui.get("hidden_cols") or []))
            self.view.append_column(col)
            col.get_button().connect("button-press-event", self.on_header_click)

        sw = Gtk.ScrolledWindow()
        sw.add(self.view)
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        v.pack_start(sw, True, True, 0)
        self.list_note = Gtk.Label(xalign=0, margin_start=14, margin_end=14, margin_top=4, margin_bottom=4)
        self.list_note.set_line_wrap(True)
        self.list_note.get_style_context().add_class("sb-dim")
        self.list_note.set_no_show_all(True)
        v.pack_start(self.list_note, False, False, 0)
        v.pack_start(self.build_actions(), False, False, 0)
        return v

    def build_details(self):
        self.side = Gtk.ScrolledWindow()
        self.side.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.side.get_style_context().add_class("sb-side")
        self.side.set_size_request(300, -1)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                      spacing=DENSITY[self.density]["gap"], margin=18)
        self.d_box = box
        self.side.add(box)

        self.d_title = Gtk.Label(xalign=0, selectable=True)
        self.d_title.set_line_wrap(True)
        self.d_title.set_max_width_chars(28)
        self.d_title.get_style_context().add_class("sb-title")
        box.pack_start(self.d_title, False, False, 0)

        self.d_pills = WrapBox()                       # wraps onto a second line when narrow
        box.pack_start(self.d_pills, False, False, 0)

        self.d_family = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.pack_start(self.d_family, False, False, 0)

        self.d_sum = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.d_sum.get_style_context().add_class("sb-summary")
        box.pack_start(self.d_sum, False, False, 4)

        grid = Gtk.Grid(column_spacing=12, row_spacing=6)
        self.d_fields = {}
        for r, key in enumerate(("Now", "Folder", "Last active", "Size", "Context", "Session ID")):
            k = Gtk.Label(label=key.upper(), xalign=1)
            k.get_style_context().add_class("sb-key")
            v = Gtk.Label(xalign=0, selectable=True)
            v.set_line_wrap(True)
            v.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            no_hyphens = Pango.AttrList()                 # folder names wrap without a made-up hyphen
            no_hyphens.insert(Pango.attr_insert_hyphens_new(False))
            v.set_attributes(no_hyphens)
            v.set_max_width_chars(30)
            grid.attach(k, 0, r, 1, 1)
            grid.attach(v, 1, r, 1, 1)
            self.d_fields[key] = v
        box.pack_start(grid, False, False, 4)

        self.d_prompts = []
        for key in ("How it started", "Last thing you asked"):
            k = Gtk.Label(label=key.upper(), xalign=0)
            k.get_style_context().add_class("sb-key")
            v = Gtk.Label(xalign=0, selectable=True)
            v.set_line_wrap(True)
            v.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            v.set_max_width_chars(36)
            v.get_style_context().add_class("sb-prompt")
            box.pack_start(k, False, False, 0)
            box.pack_start(v, False, False, 0)
            self.d_prompts.append((k, v))

        acts = WrapBox(margin_top=6)                  # buttons wrap when the panel is narrow
        acts2 = WrapBox()
        self.d_open = self._btn("Open", "media-playback-start-symbolic", "", self.on_open,
                                "suggested-action")
        acts.pack_start(self.d_open, False, False, 0)
        acts.pack_start(self._btn("Read", "accessories-text-editor-symbolic",
                                  "Read the conversation without opening the session   Space",
                                  self.on_read), False, False, 0)
        acts2.pack_start(self._btn_keep("d_hand", "Hand over", "go-jump-symbolic",
                                  "The session writes everything down, then part 2 opens with "
                                  "the same settings", self.on_handover), False, False, 0)
        acts2.pack_start(self._btn("Copy resume command", "edit-copy-symbolic",
                                  "Copies:  cd <folder> && claude --resume <id>",
                                  self.copy_resume), False, False, 0)
        box.pack_start(acts, False, False, 0)
        box.pack_start(acts2, False, False, 0)
        self.d_empty = Gtk.Label(xalign=0)
        self.d_empty.set_line_wrap(True)
        self.d_empty.set_max_width_chars(36)
        self.d_empty.get_style_context().add_class("sb-dim")
        box.pack_start(self.d_empty, False, False, 0)
        return self.side

    def build_log(self):
        self.logbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        head = Gtk.Label(xalign=0, margin_start=10, margin_top=4, margin_bottom=2)
        head.set_markup("<small><b>ACTIVITY</b></small>")
        head.get_style_context().add_class("sb-dim")
        self.logbox.pack_start(head, False, False, 0)
        self.log = Gtk.TextView(editable=False, cursor_visible=False, left_margin=10,
                                top_margin=4, bottom_margin=4)
        self.log.get_style_context().add_class("sb-log")
        ls = Gtk.ScrolledWindow()
        ls.set_size_request(-1, 60)
        ls.add(self.log)
        self.logbox.pack_start(ls, True, True, 0)
        return self.logbox

    def show_all(self):
        super().show_all()
        self.fit_side()
        self.logbox.set_visible(self.show_log.get_active())

    # ---- remembering the layout ------------------------------------------------------

    def on_state(self, _w, ev):
        self.fullscreened = bool(ev.new_window_state & Gdk.WindowState.FULLSCREEN)
        self.maximized = bool(ev.new_window_state & Gdk.WindowState.MAXIMIZED)

    def _btn_keep(self, name, *a, **k):
        b = self._btn(*a, **k)
        setattr(self, name, b)
        return b

    def save_ui(self):
        if getattr(self, "_quiet_sort", False):
            return
        col, order = self.sort.get_sort_column_id()
        ui = dict(self.ui)
        if col is not None and col >= 0:
            ui.update(col=int(col), order=int(order))
        if not self.fullscreened and not getattr(self, "maximized", False):
            w, h = self.get_size()
            ui.update(w=w, h=h)
        ui.update(max=getattr(self, "maximized", False),
                  sidew=max(300, getattr(self, "_sidew", 440)),
                  logh=max(60, getattr(self, "_logh", 140)), small=self.show_small.get_active(),
                  side=self.show_side.get_active(), log=self.show_log.get_active(),
                  autosum=self.auto_sum.get_active(), open_chat=self.open_chat.get_active(),
                  check_hand=self.check_hand.get_active(),
                  view=getattr(self, "view_key", "all"),
                  theme=self.ui.get("theme", SYSTEM), density=self.density,
                  scale=self.scale_pct,
                  colw={c.sb_name: c.get_width() for c in self.view.get_columns()
                        if getattr(c, "sb_name", "") != "Session"},
                  hidden_cols=[c.sb_name for c in self.view.get_columns()
                               if not c.get_visible()])
        self.ui = ui
        try:
            os.makedirs(STATE, exist_ok=True)
            atomic_write(UI, json.dumps(ui))         # a full disk can't leave it half-written
        except OSError:
            pass

    def on_hpane_alloc(self, pane, alloc):
        """The details panel keeps its width, so a bigger window widens the list."""
        if not self._side_set and alloc.width > 600:
            self._side_set = True
            pane.set_position(alloc.width - int(self.ui.get("sidew", 440)))
        elif self._side_set and getattr(self, "_last_w", alloc.width) != alloc.width:
            pane.set_position(alloc.width - self._sidew)
        self._last_w = alloc.width
        self._sidew = alloc.width - pane.get_position()

    def on_vpane_alloc(self, pane, alloc):
        if not self._log_set and alloc.height > 200:
            self._log_set = True
            pane.set_position(alloc.height - int(self.ui.get("logh", 140)))
        elif self._log_set and getattr(self, "_last_h", alloc.height) != alloc.height:
            # window resized: keep the log the same height
            pane.set_position(alloc.height - self._logh)
        self._last_h = alloc.height
        self._logh = alloc.height - pane.get_position()

    def on_quit(self, *_):
        if getattr(self, "_moving", False) and not self.confirm(
                "Sessions are still being moved. If you quit now, the move stops part-way; nothing is "
                "lost, and restoring finishes it.\n\nQuit anyway?", "Quit", True):
            return True
        self.save_ui()
        from . import meaning
        meaning.stop()                                # the search model goes with the window
        return False

    def on_new(self, folder=None):
        from .newsession import NewSessionDialog
        d = NewSessionDialog(self, folder)
        d.show_all()
        d.model_other.set_visible(d.model.get_active_id() == "other")
        d.run()
        res = getattr(d, "result", None)
        d.destroy()
        if res:
            ok, msg = res
            self.say(f"  ➕ new session — {msg}" if ok else f"  ❌ new session: {msg}")
            if ok:
                GLib.timeout_add_seconds(5, lambda: (self.reload(), False)[1])

    def toggle_fullscreen(self):
        self.unfullscreen() if self.fullscreened else self.fullscreen()

    # ---- data ------------------------------------------------------------------------

    def say(self, t):
        buf = self.log.get_buffer()
        adj = self.log.get_parent().get_vadjustment() if hasattr(self.log.get_parent(), "get_vadjustment") else None
        at_end = not adj or adj.get_value() >= adj.get_upper() - adj.get_page_size() - 40
        buf.insert(buf.get_end_iter(), f"{time.strftime('%H:%M:%S')}  {t}\n")
        if buf.get_line_count() > 3000:               # the oldest lines go
            buf.delete(buf.get_start_iter(), buf.get_iter_at_line(buf.get_line_count() - 2500))
        if at_end:                                    # don't pull you down while you read older lines
            self.log.scroll_to_iter(buf.get_end_iter(), 0.0, False, 0, 0)

    def reload(self):
        self._reload_no = no = getattr(self, "_reload_no", 0) + 1

        def work():
            try:
                s = all_sessions()
            except Exception as e:           # never take the window down
                GLib.idle_add(self.say, f"❌ could not read sessions: {e}")
                return
            # an older reading that finishes late must not bring back what has gone since
            GLib.idle_add(lambda: (no == self._reload_no and self.loaded(s), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def context_markup(self, s):
        """How full an open session's context is: amber from 80%, red from 95%."""
        c = context.read(s["path"])
        if not c:
            return ""
        if c["pct"] is None:
            return ""
        n = f"{c['pct']:.0f}%"
        if c["pct"] >= 95:
            return f'  <span foreground="{RED}"><b>{n} full</b></span>'
        if c["pct"] >= 80:
            return f'  <span foreground="{AMBER}"><b>{n} full</b></span>'
        return f'  <span alpha="55%">{n}</span>'

    def status_rank(self, sid):
        """Needs you, working, open, closed, and last the ones whose folder is missing."""
        lv = self.live.get(sid)
        if lv:
            return {"waiting": 0, "busy": 1, "shell": 1}.get(lv["status"], 2)
        s = self.by_id.get(sid) or {}
        return 4 if s.get("cwd") and not self._folder_there(s["cwd"]) else 3

    def _folder_there(self, path):
        """Is the folder there? Asked of the disk at most every 30 s (sorting asks a lot)."""
        t, seen = getattr(self, "_dirs", (0, {}))
        if time.time() - t > 30:
            t, seen = time.time(), {}
            self._dirs = (t, seen)
        if path not in seen:
            seen[path] = os.path.isdir(path)
        return seen[path]

    # ---- families in the list ---------------------------------------------------------

    FAM_MODES = [("group", "Grouped", "A session's earlier parts sit just under its newest part, whatever "
                  "you sort by. Click ▾ beside a title to fold them away."),
                 ("hide", "Grouped, earlier parts folded away", "Only the newest part shows, with how many came "
                  "before: click ▸ to see them. Search still finds them all."),
                 ("off", "Off", "Every session on its own, by time.")]
    FAM_LOOKS = [("small", "Smaller"), ("faded", "Smaller and faded"), ("italic", "Smaller, faded and italic")]

    def fam_mode(self):
        return self.ui.get("fam_mode", "group")

    def find_families(self):
        """{id: (family's newest time, is it the newest part, how many parts)} for sessions with
        known earlier or later parts. Each family's newest part leads it."""
        st, out = self._detail_state(), {}
        self._head, self._root, self._members = {}, {}, {}
        by_root = {}
        root_of = {}
        for s in self.sessions:
            up = family.ancestors(s["id"], st)
            root = up[-1] if up else s["id"]          # even if that oldest part has been binned
            by_root.setdefault(root, []).append(s)
            root_of[s["id"]] = root
        for members in by_root.values():
            if len(members) < 2:
                continue
            shown = [m for m in members if not m["archived"]] or members
            parents = {family.parent(m["id"], st) for m in members}
            ends = [m for m in shown if m["id"] not in parents] or shown     # continued by none of them
            head = max(ends, key=lambda x: x["mtime"])      # the latest part leads, even if an earlier one was reopened
            for m in members:
                out[m["id"]] = (head["mtime"], m is head, len(members))
                self._head[m["id"]] = head["id"]
                self._root[m["id"]] = root_of[head["id"]]
            self._members[head["id"]] = [m["id"] for m in members]
        self._fam = out

    def fam_folded(self, sid):
        """Are this family's earlier parts folded away? Your choice per family, else the setting."""
        root = getattr(self, "_root", {}).get(sid)
        if root is None:
            return False
        v = self.ui.get("fam_fold", {}).get(root)
        return self.fam_mode() == "hide" if v is None else bool(v)

    def fam_toggle(self, sid):
        """Fold or unfold the family this session belongs to."""
        root = getattr(self, "_root", {}).get(sid)
        if root is None or self.fam_mode() == "off":
            return
        fold = dict(self.ui.get("fam_fold", {}))
        fold[root] = not self.fam_folded(sid)
        self.ui["fam_fold"] = {k: v for k, v in fold.items() if k in self._root.values()}
        self.save_ui()
        head = self._head.get(sid, sid)
        self.restyle_families()
        if fold[root] and sid != head:                # its part went out of sight: keep the family selected
            self.go_to(head)

    def fam_sort(self, base):
        """A sort that keeps each family together: families are placed by their newest part
        (by status: by their most urgent part), and inside a family the newest part comes
        first, then the rest newest first, whichever way the column is sorted."""
        def cmp(model, a, b, d):
            if self.fam_mode() == "off":
                return base(model, a, b, d)
            ia, ib = model[a][C_ID], model[b][C_ID]
            heads = getattr(self, "_head", {})
            ha, hb = heads.get(ia, ia), heads.get(ib, ib)
            down = self.sort.get_sort_column_id()[1] == Gtk.SortType.DESCENDING
            if ha == hb and ia != ib:                 # one family: newest part, then newest first
                ka = (ia == ha, model[a][C_MTIME])
                kb = (ib == hb, model[b][C_MTIME])
                r = (ka < kb) - (ka > kb)
                return -r if down else r
            ra, rb = self._family_rep(ha, base), self._family_rep(hb, base)
            if ra is None or rb is None:
                return base(model, a, b, d)
            r = base(self.store, ra, rb, d)
            if r == 0 and ha != hb:                   # level: never let two families mix
                x, y = (self.store[ra][C_MTIME], ha), (self.store[rb][C_MTIME], hb)
                r = (x > y) - (x < y)
            return r
        return cmp

    def _family_rep(self, head, base):
        """The store row that stands for a family when sorting (None: not in the list)."""
        at = getattr(self, "_row_at", {})
        ids = getattr(self, "_members", {}).get(head) or [head]
        if base == self.status_sort and len(ids) > 1:
            head = min(ids, key=lambda i: (self.status_rank(i), i != head))
        if head not in at:
            return None
        try:
            it = self.store.get_iter(Gtk.TreePath(at[head]))
        except (ValueError, TypeError):
            return None
        return it if self.store[it][C_ID] == head else None

    def _bytes_sort(self, model, a, b, _d):
        x, y = model[a][C_BYTES], model[b][C_BYTES]
        return (x > y) - (x < y)

    def _time_only(self, model, a, b, _d):
        x, y = model[a][C_MTIME], model[b][C_MTIME]
        return (x > y) - (x < y)

    def set_family_view(self, mode=None, look=None):
        if mode:
            self.ui["fam_mode"] = mode
            self.ui.pop("fam_fold", None)             # a new setting counts for every family again
        if look:
            self.ui["fam_look"] = look
        self.save_ui()
        self.restyle_families()

    def restyle_families(self):
        """Families changed (a link, or a setting): redraw titles, then filter and sort again."""
        self.find_families()
        for row in self.store:
            s = self.by_id.get(row[C_ID])
            if s:
                row[C_TITLE_MK] = self.title_markup(s)
                row[C_MTIME] = s["mtime"] + 0.0           # touching it re-sorts the row
        self.filter.refilter()
        self.rebuild_nav()

    def time_sort(self, model, a, b, _d):
        """Last active: newest first, and in Grouped, a family stays together under its newest part.
        While searching by description, the best matches come first."""
        rank = getattr(self, "_gist_rank", {}) if self.hits and self.gist.get_active() else {}
        if rank:
            x, y = rank.get(model[a][C_ID], 999), rank.get(model[b][C_ID], 999)
            return (y > x) - (y < x)                  # the list is shown newest (highest) first

        return self._fam_time(model, a, b, _d)

    def earlier_markup(self, text):
        """How an earlier part of a family looks (Appearance)."""
        look = self.ui.get("fam_look", "faded")
        attrs = ' size="smaller"' + (' alpha="70%"' if look in ("faded", "italic") else "") + \
            (' style="italic"' if look == "italic" else "")
        return f"<span{attrs}>{text}</span>"

    def status_sort(self, model, a, b, _d):
        x, y = self.status_rank(model[a][C_ID]), self.status_rank(model[b][C_ID])
        if x != y:
            return -1 if x < y else 1
        m, n = model[a][C_MTIME], model[b][C_MTIME]   # within each: newest first
        return (m < n) - (m > n)

    def draw_cell(self, _col, cell, model, it, n):
        """On the selected row, text keeps the row's own colour: green on a green highlight
        can't be read."""
        mk = model[it][n] or ""
        if "foreground=" in mk and self.view.get_selection().iter_is_selected(it):
            mk = re.sub(r' foreground="[^"]*"', "", mk)
        cell.set_property("markup", mk)

    def status_markup(self, s, live):
        lv = live.get(s["id"])
        if lv and lv["status"] == "waiting":
            return (f'<span foreground="{AMBER}"><b>⏳ needs you</b></span>'
                    + self.context_markup(s))
        if lv:
            mk = f'<span foreground="{GREEN}">●</span> <b>open</b>'
            if lv["status"] in ("busy", "shell"):
                mk = f'<span foreground="{GREEN}">◐</span> <b>working</b>'
            if lv["remote"]:
                mk += f'  <span foreground="{PURPLE}">📱</span>'
            return mk + self.context_markup(s)
        if s.get("cwd") and not os.path.isdir(s["cwd"]):
            return f'<span foreground="{AMBER}">⚠ no folder</span>'
        return '<span alpha="45%">○</span>'

    def detail_line(self, s):
        """The Detailed view's third line: what matters most about a session."""
        rec, _stale = cached_summary(s)
        if not rec:
            return ""
        wait = waiting_items(s, self._detail_state())
        if wait:
            # bold, not coloured: it must also be readable on the selected row
            return (f'<b>Waiting on you:</b> {_esc(wait[0][:110])}'
                    + (f" (+{len(wait) - 1})" if len(wait) > 1 else ""))
        left = real_items(rec["summary"].get("outstanding"))
        if left:
            return f"Left to do: {_esc(left[0][:110])}" + (
                f" (+{len(left) - 1})" if len(left) > 1 else "")
        return "<span alpha='70%'>Nothing left to do</span>"

    def _detail_state(self):
        """state.json, read at most once a second (one row after another needs it)."""
        t, st = getattr(self, "_dst", (0, None))
        if time.time() - t > 1:
            st = load_state()
            self._dst = (time.time(), st)
        return st

    def name_size_col(self):
        self.size_col.set_title("Size" if self.density == "compact" else "Model · size")

    def size_markup(self, s):
        size = _esc(size_h(s["size"]))
        m = "" if self.density == "compact" else model_of(s)
        return f"{_esc(m)}\n<small><span alpha='60%'>{size}</span></small>" if m else size

    def title_markup(self, s):
        hit = self.hits.get(s["id"]) if getattr(self, "hits", None) else None
        if hit:
            n, snip = hit
            snip = self._snippet_markup(snip, 220)
            star = "⭐ " if s.get("fav") else ""
            mode = getattr(self, "_hits_mode", "") if self.gist.get_active() else ""
            what = (f"{n}% match" if mode == "meaning" else
                    f"{n} of the words" if mode == "words" else
                    f"{n} match{'es' if n != 1 else ''}")
            return (f"<b>{star}{_esc(s['title'])}</b>  <small><span alpha='60%'>{what}</span></small>"
                    f"\n<small>{snip}</small>")
        f = getattr(self, "_fam", {}).get(s["id"]) if self.fam_mode() != "off" else None
        if f and not f[1]:                            # an earlier part, under its newest one
            return "    ↳ " + self.earlier_markup(self._plain_title(s))
        tail = ""
        if f:
            folded = self.fam_folded(s["id"])
            tail = (f"  <small><span alpha='60%'>🌳 +{f[2] - 1} earlier part{'s' if f[2] > 2 else ''}</span></small>"
                    if folded else f"  <small><span alpha='60%'>🌳 {f[2]} parts</span></small>")
            return ("▸ " if folded else "▾ ") + self._plain_title(s, tail)
        return self._plain_title(s, tail)

    def _plain_title(self, s, tail=""):
        if getattr(self, "density", "") == "compact":
            star = "⭐ " if s.get("fav") else ""
            grp = f"  <small><span alpha='55%'>{_esc(s['group'])}</span></small>" \
                if s.get("group") else ""
            return f"<b>{star}{_esc(s['title'])}</b>{tail}{grp}"
        sub = (s.get("first_prompt") or s.get("last_prompt") or "").replace("\n", " ")
        star = "⭐ " if s.get("fav") else ""
        grp = f"{s['group']} · " if s.get("group") else ""
        par = self.by_id.get(family.parent(s["id"], self._detail_state()))
        if par and self.fam_mode() == "off":          # grouped, the list itself shows it
            grp = f"↳ {par['title'][:34]} · " + grp
        if sub and sub[:60] != s["title"][:60]:
            line2 = grp + sub[:140]
        else:
            line2 = grp.rstrip(" ·")
        top = f"<b>{star}{_esc(s['title'])}</b>{tail}"
        if getattr(self, "density", "") == "spacious":
            more = self.detail_line(s)
            if more:
                line2 = line2 or " "
                return (top + f"\n<small><span alpha='60%'>{_esc(line2)}</span></small>"
                        f"\n<small>{more}</small>")
        return top + (f"\n<small><span alpha='60%'>{_esc(line2)}</span></small>" if line2 else "")

    def loaded(self, sessions):
        self.sessions = sessions
        self.by_id = {s["id"]: s for s in sessions}
        self.agents_changed()
        for c, p in family.match(sessions):
            self.say(f"  🌳 {self.by_id[c]['title'][:40]} continues "
                     f"{self.by_id.get(p, {}).get('title', p)[:40]}")
        self.live = live_sessions()
        snapshot(self.live, sessions)
        keep = self.selected_ids()
        place = self.view.get_vadjustment().get_value() if self.view.get_vadjustment() else 0
        self._dst = (0, None)
        self.find_families()
        self.store.clear()
        self._row_at = {s["id"]: i for i, s in enumerate(sessions)}
        for s in sessions:
            self.store.append([s["id"], True, s["title"], short_dir(s["cwd"]), ago(s["mtime"]),
                               self.size_markup(s), status_of(s, self.live), s["mtime"],
                               float(s["size"]), self.title_markup(s),
                               self.status_markup(s, self.live), badge(agents.agent_of(s))])
        col, way = self.sort.get_sort_column_id()
        if col is not None and col >= 0:              # sort again now every row is there: while
            self._quiet_sort = True                   # half filled, families couldn't be compared
            try:
                self.sort.set_sort_column_id(C_DIR if col != C_DIR else C_TITLE, way)
                self.sort.set_sort_column_id(col, way)
            finally:
                self._quiet_sort = False
        sel = self.view.get_selection()
        for row in self.sort:
            if row[C_ID] in keep:
                sel.select_iter(row.iter)
        if place:                                     # where you had scrolled to
            GLib.idle_add(lambda: (self.view.get_vadjustment().set_value(place), False)[1])
        self.update_summary()
        self.show_details()
        self.rebuild_nav()
        self.show_note()
        if self.view_key == "needs" and not self.typing_answer():
            self.render_needs()
        self.build_index_async()            # incremental: only new text is read

    def show_note(self):
        """Under the list: why it is empty, or what isn't shown."""
        small = [s for s in self.sessions if is_small(s) and not s["archived"] and s["id"] not in self.live]
        text = ""
        if not self.sessions:
            text = (f"No sessions yet. Musterpoint looks in {short_dir(PROJECTS)}. Press New to start one."
                    if not no_claude() else no_claude())
        elif small and not self.show_small.get_active() and self.view_key == "all":
            text = (f"{len(small)} very short session{'s are' if len(small) != 1 else ' is'} not shown. "
                    "To see them: ☰ > Settings > Show very short sessions")
        elif CFG.get("demo"):
            text = "This is the demo: made-up sessions."
        self.list_note.set_text(text)
        self.list_note.set_visible(bool(text))

    def tick(self):
        try:
            self._tick()
        except Exception as e:                        # one bad file must not stop the refresh
            if str(e) != getattr(self, "_tick_err", None):
                self._tick_err = str(e)
                self.say(f"⚠ refresh problem: {e}")
        return True

    def _tick(self):
        """Every 5 s: refresh only who is open (cheap), not the whole index."""
        live = live_sessions()
        self.update_load()
        key = lambda d: {k: (v["remote"], v["status"]) for k, v in d.items()}
        full = {k: round((context.read(self.by_id[k]["path"]) or {}).get("pct") or 0)
                for k in live if k in self.by_id}
        if key(live) != key(self.live) or full != getattr(self, "_full", full):
            self.live = live
            snapshot(live, self.sessions)
            for row in self.store:
                s = self.by_id.get(row[C_ID])
                if s:
                    row[C_STATUS] = status_of(s, live)
                    row[C_STATUS_MK] = self.status_markup(s, live)
            self.update_summary()
            self.show_details()
            self.rebuild_nav()
            if self.view_key == "needs" and not self.typing_answer():
                self.render_needs()
        self._full = full
        one = self.selected_ids()                    # the details panel's live line
        if len(one) == 1 and one[0] in live and one[0] in self.by_id:
            self.d_fields["Now"].set_text(activity.line(self.by_id[one[0]], live[one[0]]) or "—")
        # a fork, a part 2 or a session started elsewhere: read the list again
        new = [k for k, v in live.items() if k and v["kind"] == "interactive"
               and (k not in self.by_id or not os.path.exists(self.by_id[k]["path"]))]
        tried = getattr(self, "_reload_tries", {})
        new = [k for k in new if tried.get(k, 0) < 3 or time.time() - tried.get(k + "@", 0) > 300]
        if new and time.time() - getattr(self, "_reloaded", 0) > 20:
            self._reloaded = time.time()             # one with no messages yet has no file: look
            for k in new:                            # three times, then every 5 minutes
                tried[k], tried[k + "@"] = tried.get(k, 0) + 1, time.time()
            self._reload_tries = tried
            self.reload()
        self.check_summaries()
        if getattr(self, "_ticks", 0) % 12 == 11:     # about once a minute
            self.refresh_grown()
            from . import meaning
            meaning.stop(only_if_idle=True)           # the search model: 10 minutes unused
        if note_lost(getattr(self, "_prev_live", {}), live):
            self.say("⚠ several sessions closed at the same moment: see the bar at the top.")
            self.update_summary()
        self._prev_live = live
        self.check_handovers(live)
        self.check_claims(live)
        # summaries written by the background helper: pick them up every ~30 s
        self._ticks = getattr(self, "_ticks", 0) + 1
        if self._ticks % 6 == 0:
            self.refresh_groups()
        return True

    def refresh_grown(self):
        """Bring size, time and title of sessions that have grown up to date, in place."""
        # Other tools' chats are found by reading their own files, which works whether or not the
        # tool is installed here: so always look (once a minute, in the background)
        if getattr(self, "_growing", False):
            return
        self._growing = True

        def work():
            try:                                      # also reads the other tools' chats again
                new = {s["id"]: s for s in all_sessions()}
            finally:
                self._growing = False
            GLib.idle_add(lambda: (self.grown(new), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def grown(self, new):
        if any(n.get("agent") and i not in self.by_id for i, n in new.items()):
            self.reload()                             # a new Codex or OpenCode chat
            return
        for row in self.store:
            s, n = self.by_id.get(row[C_ID]), new.get(row[C_ID])
            if s:
                row[C_WHEN] = ago((n or s)["mtime"])
            if not s or not n or all(s.get(k) == n.get(k) for k in (
                    "size", "mtime", "title", "path", "cwd", "in_archive")):
                continue
            s.update(n)
            row[C_TITLE], row[C_WHEN], row[C_SIZE] = s["title"], ago(s["mtime"]), self.size_markup(s)
            row[C_MTIME], row[C_BYTES] = s["mtime"], float(s["size"])
            row[C_TITLE_MK] = self.title_markup(s)
        self.restyle_families()                       # a part used again may now be the newest
        self.show_details()
        self.build_index_async()                      # so search and Usage have the new words too

    def check_summaries(self):
        """Redraw what shows summaries when the helper has written a new one. Waits while
        you are typing, so nothing moves under you."""
        try:
            sig = {e.name: e.stat().st_mtime_ns for e in os.scandir(SUMMARY_DIR)}
        except OSError:
            sig = {}
        old = getattr(self, "_sum_sig", None)
        if old is None or sig == old or self.typing_answer():
            self._sum_sig = sig if old is None else old
            return
        self._sum_sig = sig
        self._sum_shown = None
        self.show_details()
        self._nav_sig = None
        self.rebuild_nav()
        if self.view_key == "needs":
            self.render_needs()

    def refresh_groups(self):
        """Pick up groups/summaries the helper has written since, without a full reload."""
        st = load_state()
        changed = False
        for s in self.sessions:
            g = group_of(s["id"], st)
            if g != s["group"]:
                s["group"] = g
                changed = True
        if changed:
            for row in self.store:
                s = self.by_id.get(row[C_ID])
                if s:
                    row[C_TITLE_MK] = self.title_markup(s)
        self._nav_sig = None
        self.rebuild_nav()

    def on_banner(self, _bar, resp):
        lost = getattr(self, "_banner_lost", [])
        if not lost and self.paused_ids():            # paused with Pause all
            if resp == 2:
                update_state(lambda st: st.pop("paused", None))
                self.update_summary()
            else:
                self.on_reopen()
            return
        if resp == 2:
            if lost:
                update_state(lambda st: st["lost"].update(ids=[]))
                self.update_summary()
            else:
                self.ui["banner_off"] = boot_time()   # until the next restart
                self.banner.hide()
        elif lost:
            self.launch(lost)
        else:
            self.on_reopen()

    def update_summary(self):
        inter = {k: v for k, v in self.live.items() if k and v["kind"] in ("interactive", "agent")}
        rc = sum(1 for v in inter.values() if v["remote"])
        needs = sum(1 for v in inter.values() if v["status"] == "waiting")
        self.header.set_subtitle(f"{len(inter)} open · {rc} on your phone · "
                                 + (f"⏳ {needs} need{'s' if needs == 1 else ''} you · " if needs else "")
                                 + f"{len(self.sessions)} conversations")
        n = len(bin_items())
        self.update_bin_icon(n > 0)
        ids, how = before_reboot(self.sessions)
        todo = [i for i in ids if i not in self.live and i in self.by_id]
        lost = [i for i in lost_sessions(self.live) if i in self.by_id]
        self._banner_lost = lost
        if lost:
            names = ", ".join(self.by_id[i]["title"][:30] for i in lost[:4])
            more = f" and {len(lost) - 4} more" if len(lost) > 4 else ""
            self.banner_lbl.set_markup(f"<b>{len(lost)} sessions closed at the same moment</b> "
                                       f"— a crash, or a window shut with all its tabs:\n"
                                       f"{_esc(names + more)}")
            self.banner.show()
            self.banner_lbl.show()
        elif self.paused_ids():
            p = self.paused_ids()
            names = ", ".join(self.by_id[i]["title"][:30] for i in p[:4])
            more = f" and {len(p) - 4} more" if len(p) > 4 else ""
            when = time.strftime("%H:%M", time.localtime((load_state().get("paused") or {}).get("when", time.time())))
            self.banner_lbl.set_markup(f"<b>{len(p)} session{'s' if len(p) != 1 else ''} paused</b> at {when}:\n"
                                       f"{_esc(names + more)}")
            self.banner.show()
            self.banner_lbl.show()
        elif todo and self.ui.get("banner_off") != boot_time():
            names = ", ".join(self.by_id[i]["title"][:30] for i in todo[:4])
            more = f" and {len(todo) - 4} more" if len(todo) > 4 else ""
            self.banner_lbl.set_markup(
                f"<b>{len(todo)} session{'s' if len(todo) != 1 else ''} not reopened yet</b> "
                f"— {_esc(how)}:\n{_esc(names + more)}")
            self.banner.show()
            self.banner_lbl.show()
        else:
            self.banner.hide()

    def visible(self, model, it, _data):
        q = self.search.get_text().strip().lower()
        s = self.by_id.get(model[it][C_ID])
        if s is None or self.agent not in ("all", agents.agent_of(s)):
            return False
        v = getattr(self, "view_key", "all")
        if v == "archived":
            if not s["archived"]:
                return False
        elif s["archived"]:
            return False
        elif v == "fav" and not s["fav"]:
            return False
        elif v == "open" and s["id"] not in self.live:
            return False
        elif v.startswith("group:") and s["group"] != v[6:]:
            return False
        if not self.show_small.get_active() and is_small(s) \
                and s["id"] not in self.live and not q:
            return False
        f = getattr(self, "_fam", {}).get(s["id"])
        if f and not f[1] and self.fam_mode() != "off" and self.fam_folded(s["id"]) and not q \
                and s["id"] not in self.live \
                and bool(self.by_id.get(self._head.get(s["id"]), {}).get("archived")) == bool(s.get("archived")):
            return False                              # an earlier part: its newest part stands for it
        if q and self.gist.get_active():               # describing: nothing filters until you press Enter
            return self.hits is None or s["id"] in self.hits
        if q:
            hay = f"{s['title']} {s['cwd']} {s.get('first_prompt', '')}".lower()
            if all(w in hay for w in q.split()):
                return True
            return bool(self.hits) and s["id"] in self.hits
        return True

    # ---- search inside conversations ------------------------------------------------

    def on_gist_mode(self):
        on = self.gist.get_active()
        self.search.set_placeholder_text("Describe what you were doing, in your own words, then press Enter…"
                                         if on else "Search every conversation…")
        self.inside.set_sensitive(not on)
        self.gist_ai.set_visible(on)
        self._gist_terms = None
        self.on_search()

    def run_gist(self):
        """Search by the gist: by meaning with the search model, or with your description widened into
        words by the local model."""
        q = self.search.get_text().strip()
        if len(q) < 3:
            return
        if self.gist_ai.get_active():
            from . import meaning
            bad = meaning.missing()
            if bad and "downloaded" in bad and self.confirm(
                    "Search by meaning uses a small model (146 MB, nomic-embed-text). Download it now?\n\n"
                    "<small>It is checked against its published fingerprint, runs on the processor only, "
                    "and nothing you search for leaves this computer.</small>", "Download"):
                return self.get_meaning_model()
            if not bad:
                return self.run_meaning(q)
            self.say(f"🔎 search by meaning isn't available: {bad}. Using words instead.")
        self._search_no = no = getattr(self, "_search_no", 0) + 1
        self.index_lbl.set_markup("<small>Asking your local model what such a conversation would contain…</small>")
        from . import search as srch
        extra = self._search_extra()

        def work():
            try:
                terms, how = gist_terms(q)
                found = srch.search_any(terms, extra)
            except Exception as e:
                terms, how, found = [], f"couldn't search: {e}", []
            GLib.idle_add(lambda: (no == self._search_no and self._gist_found(terms, how, found), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _search_extra(self):
        """Titles and summaries, which count in a search too."""
        extra = {}
        for s in self.sessions:
            rec = cached_summary(s)[0]
            sm = rec["summary"] if rec else {}
            extra[s["id"]] = " ".join([s["title"], sm.get("about", "")] + list(sm.get("done") or [])
                                      + list(sm.get("outstanding") or []))
        return extra

    def get_meaning_model(self):
        from . import meaning
        self.index_lbl.set_markup("<small>Downloading the search model…</small>")

        def work():
            bad = meaning.download(lambda f: GLib.idle_add(
                self.index_lbl.set_markup, f"<small>Downloading the search model… {f:.0%}</small>"))
            GLib.idle_add(lambda: (self.say(f"❌ {bad}") if bad else (self.say("🔎 search model ready"),
                                                                      self.run_gist()), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def run_meaning(self, q):
        """By meaning: bring the numbers up to date (only what changed), then find the closest."""
        from . import meaning
        self._search_no = no = getattr(self, "_search_no", 0) + 1
        self.index_lbl.set_markup("<small>Starting the search model…</small>")
        sessions = list(self.sessions)
        extra = self._search_extra()

        def note(text):
            GLib.idle_add(lambda: (no == self._search_no and self.index_lbl.set_markup(f"<small>{text}</small>"), False)[1])

        def work():
            try:
                bad = meaning.ensure()
                if bad:
                    raise RuntimeError(bad)
                # a few of the newest now; the background helper reads the rest when the computer is quiet
                meaning.refresh(sessions, lambda a, b: note(f"Reading the newest sessions: {a} of {b}"), most=15)
                left = meaning.waiting(sessions)
                found = meaning.find_both(q, extra)
            except Exception as e:
                meaning.stop()
                GLib.idle_add(lambda: (self.say(f"❌ search by meaning: {e}"), False)[1])
                note(f"Search by meaning didn't work: {_esc(str(e))[:120]}")
                return
            meaning.stop()                            # done: it closes straight away, freeing the memory
            GLib.idle_add(lambda: (no == self._search_no and self._meaning_found(found, left), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def _show_results(self):
        """Search results are in the list: show the list, from whichever page you were on."""
        if self.view_key in ("needs", "today", "usage", "machine"):
            for r in self.nav.get_children():
                if r.key == "all":
                    self.nav.select_row(r)
        elif self.pages.get_visible_child_name() == "chat":
            self.hide_chat()

    def _meaning_found(self, found, left=0):
        top = found[:30]
        self._hits_mode = "meaning"
        self.hits = {sid: (close, piece if "«" in piece else " ".join(piece.split())[:200])
                     for sid, close, piece in top}
        self._gist_rank = {sid: n for n, (sid, _c, _p) in enumerate(top)}
        self.index_lbl.set_markup(f"<small>{len(top)} session{'s' if len(top) != 1 else ''}, closest in meaning "
                                  "first (search model)" + (f". {left} older session{'s are' if left != 1 else ' is'} "
                                  "still being read in the background" if left else "") + "</small>")
        self._restyle_hits()
        self.filter.refilter()
        self.sort.set_sort_column_id(C_MTIME, Gtk.SortType.DESCENDING)
        self._show_results()

    def _gist_found(self, terms, how, found):
        self._gist_terms = terms
        self._hits_mode = "words"
        top = found[:30]
        self.hits = {sid: (len(t), snip) for sid, t, snip in top}
        self._gist_rank = {sid: n for n, (sid, _t, _s) in enumerate(top)}
        self.index_lbl.set_markup(f"<small>{len(top)} session{'s' if len(top) != 1 else ''}, best first. "
                                  f"Looked for {_esc(', '.join(terms[:14]))}{'…' if len(terms) > 14 else ''} "
                                  f"({_esc(how)})</small>")
        self._restyle_hits()
        self.filter.refilter()
        self.sort.set_sort_column_id(C_MTIME, Gtk.SortType.DESCENDING)
        self._show_results()

    def on_search(self):
        q = self.search.get_text().strip()
        if self.gist.get_active():                    # describing: only on Enter (it asks the model)
            if not q:
                self.hits, self._gist_rank = None, {}
                self.index_lbl.set_text("")
                self._restyle_hits()
                self.filter.refilter()
            return
        if getattr(self, "_search_timer", None):
            GLib.source_remove(self._search_timer)
            self._search_timer = None
        self._search_no = getattr(self, "_search_no", 0) + 1     # a search still running is out of date
        if not q or not self.inside.get_active() or len(q) < 2:
            self.hits = None
            self.index_lbl.set_text("")
            self._restyle_hits()
            self.filter.refilter()
            return
        self._search_timer = GLib.timeout_add(250, self._run_search)

    def _run_search(self):
        self._search_timer = None
        from . import search as srch
        q = self.search.get_text().strip()
        self._search_no = no = getattr(self, "_search_no", 0) + 1

        def work():
            try:
                hits = srch.search(q)
            except Exception:
                hits = {}
            GLib.idle_add(lambda: (no == self._search_no and self._found(hits), False)[1])
        threading.Thread(target=work, daemon=True).start()
        return False

    def _found(self, hits):
        self.hits = hits
        n = sum(c for c, _ in self.hits.values())
        self.index_lbl.set_markup(f"<small>{n} match{'es' if n != 1 else ''} in "
                                  f"{len(self.hits)} session{'s' if len(self.hits) != 1 else ''}"
                                  "</small>")
        self._restyle_hits()
        self.filter.refilter()
        if self.view_key in ("needs", "today", "usage", "machine"):
            for r in self.nav.get_children():
                if r.key == "all":
                    self.nav.select_row(r)
        elif self.pages.get_visible_child_name() == "chat":
            self.hide_chat()
        return False

    def _restyle_hits(self):
        for row in self.store:
            s = self.by_id.get(row[C_ID])
            if s:
                row[C_TITLE_MK] = self.title_markup(s)

    def _snippet_markup(self, snip, limit):
        """Search snippet with the matched words highlighted. Built piece by piece so
        tags always balance (cutting the text short never leaves one open)."""
        out, n, on = [], 0, False
        for part in re.split(r"([«»])", snip):
            if part == "«":
                on = True
                continue
            if part == "»":
                on = False
                continue
            part = part[:max(0, limit - n)]
            n += len(part)
            if part:
                out.append(f'<b><span foreground="{AMBER}">{_esc(part)}</span></b>' if on
                           else _esc(part))
            if n >= limit:
                out.append("…")
                break
        return "".join(out)

    def build_index_async(self):
        from . import search as srch

        def work():
            first = "window" not in load_state().get("scrubbed", [])
            r = srch.update(self.sessions, block=first, clean=first)
            scrub_old_copies("window")
            if r and r[0]:
                GLib.idle_add(self.say, f"🔎 search index: {r[0]} session(s) updated "
                                        f"in {r[1]} s — {srch.status()}")
        threading.Thread(target=work, daemon=True).start()

    def selected_ids(self):
        model, paths = self.view.get_selection().get_selected_rows()
        return [model[p][C_ID] for p in paths]

    # ---- details panel ----------------------------------------------------------------

    def _pill(self, text, cls):
        l = Gtk.Label(label=text)
        l.get_style_context().add_class("sb-pill")
        l.get_style_context().add_class(cls)
        return l

    def show_details(self):
        self.update_actions()
        self.show_family()
        ids = self.selected_ids()
        for c in self.d_pills.get_children():
            self.d_pills.remove(c)
        if len(ids) != 1:
            self.d_title.set_text("No session selected" if not ids else f"{len(ids)} sessions selected")
            for v in self.d_fields.values():
                v.set_text("")
            for k, v in self.d_prompts:
                k.hide()
                v.hide()
            self.d_empty.set_text("Click a session to see its details.\nCtrl+click or "
                                  "Shift+click to pick several." if not ids else
                                  "Open, phone, move and Bin act on all of them.")
            self.d_empty.show()
            self.d_open.set_sensitive(bool(ids))
            self.d_sum.hide()
            return
        s = self.by_id.get(ids[0])
        if not s:
            return
        self.d_empty.hide()
        lv = self.live.get(s["id"])
        self.d_title.set_text(s["title"])
        if lv:
            word = {"busy": "working", "shell": "working", "idle": "idle",
                    "waiting": "needs you"}.get(lv["status"], lv["status"] or "running")
            self.d_pills.pack_start(self._pill(f"● open · {word}",
                                               "sb-warn" if word == "needs you" else "sb-open"),
                                    False, False, 0)
            if lv["remote"]:
                self.d_pills.pack_start(self._pill("📱 on your phone", "sb-phone"), False, False, 0)
            elif not lv.get("tmux") and lv.get("kind") != "agent":
                self.d_pills.pack_start(self._pill("plain tab: type /remote-control", "sb-warn"),
                                        False, False, 0)
        else:
            self.d_pills.pack_start(self._pill("closed", "sb-closed"), False, False, 0)
        if s["id"] in load_state()["handovers"]:
            self.d_pills.pack_start(self._pill(
                {"failed": "🤝 handover needs you", "checking": "🔎 handover being checked",
                 "queued": "⏳ handover queued", "asking": "✉ being asked"}.get(
                    "failed" if load_state()["handovers"][s["id"]].get("failed")
                    else load_state()["handovers"][s["id"]].get("phase"), "🤝 writing its handover"),
                "sb-warn"),
                                    False, False, 0)
        c = context.read(s["path"])
        if c and c["pct"] is not None and c["pct"] >= 80:
            self.d_pills.pack_start(self._pill(f"{c['pct']:.0f}% full: hand over soon", "sb-warn"), False, False, 0)
        self.d_fields["Context"].set_text(
            "" if not c else f"about {c['pct']:.0f}% full ({c['tokens'] / 1000:,.0f}k of "
            f"{c['window'] / 1000:,.0f}k)" if c["pct"] is not None else
            f"{c['tokens'] / 1000:,.0f}k used (this model's size isn't known)")
        if s.get("cwd") and not os.path.isdir(s["cwd"]):
            self.d_pills.pack_start(self._pill("⚠ folder not found", "sb-warn"), False, False, 0)
        if len(self.agents_here) > 1:
            self.d_pills.pack_start(Gtk.Image.new_from_pixbuf(badge(agents.agent_of(s), 20)),
                                    False, False, 0)
            self.d_pills.reorder_child(self.d_pills.get_children()[-1], 0)
        self.d_pills.show_all()
        self.d_fields["Now"].set_text(activity.line(s, lv) or ("—" if lv else "closed"))
        self.d_fields["Folder"].set_text(short_dir(s["cwd"]))
        self.d_fields["Last active"].set_text(
            f"{ago(s['mtime'])}  ·  {time.strftime('%a %d %b %Y, %H:%M', time.localtime(s['mtime']))}")
        try:
            from . import search as srch
            u = srch.usage_by_session().get(s["id"])
        except Exception:
            u = None
        self.d_fields["Size"].set_text(size_h(s["size"]) + (
            f"  ·  {u[1] / 1e3:,.0f}k tokens written" if u else ""))
        self.d_fields["Session ID"].set_text(s["id"])
        texts = (s.get("first_prompt", ""), s.get("last_prompt", ""))
        for (k, v), t in zip(self.d_prompts, texts):
            v.set_text(t[:600] or "—")
            k.show()
            v.show()
        self.d_open.get_child().get_children()[-1].set_label("Show" if lv else "Open")
        self.d_open.set_tooltip_text(helptext.tip("Show" if lv else "Open"))
        self.d_hand.set_sensitive(agents.agent_of(s) == "claude")
        self.d_hand.set_tooltip_text(helptext.tip("Hand over") if agents.agent_of(s) == "claude" else
                                     "Hand over works only with Claude sessions so far")
        self.d_open.set_sensitive(True)
        self.d_sum.show()
        if getattr(self, "_sum_shown", None) != (s["id"], s["size"]) or self._sum_want == s["id"]:
            self._sum_shown = (s["id"], s["size"])
            busy = self._sum_running and getattr(self, "_sum_doing", None) == s["id"]
            self.render_summary(s, busy=busy)
            rec, stale = cached_summary(s)
            if missing_summary(s) and self.auto_sum.get_active() and not busy \
                    and time.time() - getattr(self, "_no_model", 0) > 600:
                self.request_summary(s["id"])

    # ---- summary (local model) ---------------------------------------------------------

    def render_summary(self, s, busy=False, error=None):
        for c in self.d_sum.get_children():
            self.d_sum.remove(c)
        rec, stale = cached_summary(s)
        head = Gtk.Box(spacing=8)
        k = Gtk.Label(label="✨ SUMMARY", xalign=0)
        k.get_style_context().add_class("sb-key")
        head.pack_start(k, False, False, 0)
        if rec and not busy:
            st = rec["summary"].get("status", "")
            cls = {"finished": "sb-open", "in progress": "sb-phone"}.get(st, "sb-warn")
            head.pack_start(self._pill(st, cls), False, False, 0)
        self.d_sum.pack_start(head, False, False, 0)

        def para(text, cls=None, small=False):
            l = Gtk.Label(xalign=0)
            l.set_line_wrap(True)
            l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            l.set_max_width_chars(36)
            l.set_selectable(True)
            l.set_markup(f"<small>{_esc(text)}</small>" if small else _esc(text))
            if cls:
                l.get_style_context().add_class(cls)
            self.d_sum.pack_start(l, False, False, 0)
            return l

        if busy:
            row = Gtk.Box(spacing=8)
            sp = Gtk.Spinner()
            sp.start()
            row.pack_start(sp, False, False, 0)
            row.pack_start(Gtk.Label(label="Asking your local model…", xalign=0), False, False, 0)
            self.d_sum.pack_start(row, False, False, 0)
            para("This can take a minute if the model is busy with other work.", "sb-dim", True)
        elif rec:
            sm = rec["summary"]
            para(sm.get("about", ""))
            for title, key in (("Done", "done"), ("Still to do", "outstanding"),
                               ("Waiting on you", "waiting_on_you")):
                items = real_items(sm.get(key))
                if items:
                    t = Gtk.Label(label=title.upper(), xalign=0, margin_top=4)
                    t.get_style_context().add_class("sb-key")
                    self.d_sum.pack_start(t, False, False, 0)
                    para("\n".join(f"• {x}" for x in items))
            if s["id"] in self.live and (real_items(sm.get("outstanding"))
                                         or real_items(sm.get("waiting_on_you"))):
                self.d_sum.pack_start(self._btn("Go through this list…",
                                      "mail-send-symbolic", "Opens a message you can change "
                                      "before sending", self.on_next), False, False, 0)
            foot = Gtk.Box(spacing=8, margin_top=4)
            note = f"{rec.get('model', 'local model')} · {ago(rec['made_at'])}"
            if stale:
                note += " · the session has moved on since"
            fl = Gtk.Label(xalign=0)
            fl.set_markup(f"<small>{_esc(note)}</small>")
            fl.get_style_context().add_class("sb-dim")
            fl.set_line_wrap(True)
            fl.set_max_width_chars(28)
            foot.pack_start(fl, True, True, 0)
            if stale:                                 # only when there is something new to read
                foot.pack_end(self._btn("Update summary", "view-refresh-symbolic",
                                        "Your local model reads what has happened since",
                                        lambda: self.request_summary(s["id"], now=True)),
                              False, False, 0)
            self.d_sum.pack_start(foot, False, False, 0)
        else:
            if error:
                para(f"Couldn't summarise: {error}", "sb-dim", True)
            self.d_sum.pack_start(self._btn("Summarise with your local model", "starred-symbolic",
                                            "Your own model reads this conversation; nothing "
                                            "leaves the machine",
                                            lambda: self.request_summary(s["id"], now=True)),
                                  False, False, 0)
        self.d_sum.show_all()

    def on_summarise_all(self):
        small = self.show_small.get_active()
        todo = [s for s in self.sessions if not s["archived"] and (small or not is_small(s))
                and needs_summary(s)]
        if not todo:
            self.say("Every session already has an up-to-date summary.")
            self.on_family_find()
            return
        mins = max(1, round(len(todo) * 12 / 60))
        if not self.confirm(f"Summarise and sort <b>{len(todo)}</b> sessions with your local "
                            f"model?\n\nAbout {mins} minutes. It pauses whenever the graphics "
                            "card is busy (a game, say), and you can keep using the app.", "Start"):
            return
        from .watch import gpu_busy
        if getattr(self, "_sum_all", False):
            self.say("Already summarising them all: it carries on in the background.")
            return
        self._sum_all = True
        self.say(f"✨ summarising {len(todo)} sessions in the background…")

        def work():
            done = bad = 0
            url, why = ensure_llm()                   # can take two minutes to start
            if not url:
                self._sum_all = False
                GLib.idle_add(self.say, f"❌ can't summarise: {why}")
                return
            for s in todo:
                while gpu_busy():
                    time.sleep(30)
                try:
                    ok, rec = summarise(s)
                except Exception as e:
                    ok, rec = False, str(e)
                bad = 0 if ok else bad + 1
                if bad >= 5:
                    GLib.idle_add(self.say, f"  ❌ stopped after 5 failures in a row: {rec}")
                    break
                done += ok
                if done % 10 == 0 and ok:
                    GLib.idle_add(self.say, f"  ✨ {done} of {len(todo)} done")
                    GLib.idle_add(self.refresh_groups)
            self._sum_all = False
            GLib.idle_add(self.say, f"✨ finished: {done} of {len(todo)} summarised and sorted")
            try:
                family.look(self.sessions)            # the family scan goes with it
                GLib.idle_add(self.after_family)
            except Exception as e:
                GLib.idle_add(self.say, f"  ❌ family scan: {e}")
            GLib.idle_add(self.refresh_groups)
        threading.Thread(target=work, daemon=True).start()

    def request_summary(self, sid, now=False):
        """Ask for a summary of one session. Waits 1.5 s first (unless now), so
        clicking down the list doesn't queue a summary for every row."""
        self._sum_want = sid
        if self._sum_timer:
            GLib.source_remove(self._sum_timer)
        self._sum_timer = GLib.timeout_add(100 if now else 1500, self._sum_kick)

    def _sum_kick(self):
        self._sum_timer = None
        if self._sum_running or not self._sum_want:
            return False       # the running worker picks up the newest request next
        self._sum_running = True

        def work():
            while self._sum_want:
                sid, self._sum_want = self._sum_want, None
                s = self.by_id.get(sid)
                if not s:
                    continue
                self._sum_doing = sid
                GLib.idle_add(self._sum_update, sid, True, None)
                try:
                    ok, rec = summarise(s)
                except Exception as e:
                    ok, rec = False, str(e)
                self._sum_doing = None
                if not ok and "no local model answering" in str(rec):
                    self._no_model = time.time()      # don't ask again for every click
                GLib.idle_add(self._sum_update, sid, False, None if ok else rec)
                GLib.idle_add(self.say, f"  ✨ {s['title'][:50]} — "
                              + (f"summarised in {rec['seconds']} s" if ok else f"no summary: {rec}"))
            self._sum_running = False
            if self._sum_want:                      # arrived while finishing
                GLib.idle_add(self._sum_kick)
        threading.Thread(target=work, daemon=True).start()
        return False

    def _sum_update(self, sid, busy, error):
        if not busy and sid in self.by_id:            # its group and the row's lines follow at once
            self.refresh_groups()
            for row in self.store:
                if row[C_ID] == sid:
                    row[C_TITLE_MK] = self.title_markup(self.by_id[sid])
        if self.selected_ids() == [sid] and sid in self.by_id:
            s = self.by_id[sid]
            self._sum_shown = (sid, s["size"])
            self.render_summary(s, busy=busy, error=error)

    def copy_resume(self):
        ids = self.selected_ids()
        if len(ids) != 1 or ids[0] not in self.by_id:
            self.say("Select one session to copy its resume command.")
            return
        s = self.by_id[ids[0]]
        cmd = f"cd {shlex.quote(s['cwd'])} && claude --resume {shlex.quote(s['id'])}"
        if agents.agent_of(s) != "claude":
            argv, bad = agents.command(s["agent"], s["real"])
            if bad:
                self.say(bad)
                return
            cmd = f"cd {shlex.quote(s['cwd'])} && {shlex.join(argv)}"
        cb = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        cb.set_text(cmd, -1)
        cb.store()
        self.say(f"📋 copied: {cmd}")

    # ---- opening ---------------------------------------------------------------------

    def launch(self, ids):
        ids = [i for i in ids if i in self.by_id and i not in self.live]
        now = time.time()
        self._opening = {k: t for k, t in getattr(self, "_opening", {}).items() if now - t < 30}
        twice = [i for i in ids if i in self._opening]
        ids = [i for i in ids if i not in self._opening]
        if twice and not ids:
            self.say("Already opening: it takes a few seconds to appear.")
            return
        if not ids:
            self.say("Nothing to open (already open, or nothing selected).")
            return
        self._opening.update({i: now for i in ids})
        self.say(f"Opening {len(ids)} session{'s' if len(ids) != 1 else ''}, each with "
                 "Remote Control…")

        def work():
            n = 0
            for i in ids:
                s = self.by_id[i]
                try:
                    ok, msg = open_session(s)
                except Exception as e:
                    ok, msg = False, str(e)
                n += ok and agents.agent_of(s) == "claude"
                if not ok:
                    self._opening.pop(i, None)
                GLib.idle_add(self.say, f"  {'✅' if ok else '❌'} {s['title'][:60]} — {msg}")
                if not os.path.exists(s["path"]):      # it came back from the archive
                    GLib.idle_add(lambda: (self.reload(), False)[1])
                time.sleep(0.8)           # one at a time, so windows open in order
            if n:
                GLib.idle_add(self.say, f"{n} opened. They appear in the Claude app under Code "
                                        "within a few seconds.")
        threading.Thread(target=work, daemon=True).start()

    def show_chat(self, sid):
        """An open session as a readable chat inside this window."""
        s = self.by_id.get(sid)
        if not s:
            return
        if self.chat is None:
            try:
                from .chat import Chat
                self.chat = Chat(self, self.hide_chat, self.raise_one)
            except (ImportError, ValueError) as e:    # no WebKit: the terminal still works
                self.say(f"The chat view needs WebKit ({e}); showing the terminal instead.")
                self.raise_one(sid)
                return
            self.chat.show_all()
            self.pages.add_named(self.chat, "chat")
        sel = self.view.get_selection()               # the details panel shows the same one
        if self.selected_ids() != [sid]:
            sel.unselect_all()
            for row in self.sort:
                if row[C_ID] == sid:
                    sel.select_iter(row.iter)
        self.chat.open(s)
        self.pages.set_visible_child_name("chat")
        self.chat.make_room()
        self.chat.text.grab_focus()

    def hide_chat(self):
        self.chat.stop_mic()
        k = self.view_key
        self.pages.set_visible_child_name(k if k in self.PAGES else "list")
        self.chat.make_room()

    def show_open(self, sid):
        """What clicking an already open session does (see Settings)."""
        if self.open_chat.get_active():
            self.show_chat(sid)
        else:
            self.raise_one(sid)

    def show_in_app(self, sid):
        """Open a phone-connected session in the Claude app (or claude.ai in the browser)."""
        link = claude_link(live_sessions().get(sid))
        if not link:
            self.say("Not in the Claude app: switch its phone connection on first.")
            return
        ok, msg = open_claude_link(link)
        self.say(f"  {'🖥' if ok else '❌'} {self.by_id.get(sid, {}).get('title', sid)[:50]} — {msg}")

    def raise_one(self, sid):
        lv = live_sessions().get(sid)
        if not lv:
            self.launch([sid])
            return
        ok, msg = focus_session(self.by_id.get(sid, {"title": ""}), lv)
        self.say(f"  {'🪟' if ok else '❌'} {self.by_id.get(sid, {}).get('title', sid)[:60]} — {msg}")

    def on_open(self):
        ids = self.selected_ids()
        if len(ids) == 1 and ids[0] in self.live:
            self.show_open(ids[0])
            return
        self.launch(ids)

    def on_double_click(self, view, path, _col):
        sid = self.sort[path][C_ID]
        if sid in live_sessions():
            self.show_open(sid)
            return
        self.launch([sid])

    def on_remote(self, on):
        ids = [i for i in self.selected_ids() if i in self.live]
        if not ids:
            self.say("Select one or more OPEN sessions (● open) first.")
            return
        self.say(f"Switching the phone connection {'on' if on else 'off'} for "
                 f"{len(ids)} session{'s' if len(ids) != 1 else ''}…")

        def work():
            for i in ids:
                ok, msg = set_remote(i, on)
                t = self.by_id.get(i, {}).get("title", i[:8])
                GLib.idle_add(self.say, f"  {'✅' if ok else '❌'} {t[:60]} — {msg}")
            GLib.idle_add(lambda: (self.tick(), False)[1])     # once, not forever
        threading.Thread(target=work, daemon=True).start()

    def on_move(self):
        ids = [i for i in self.selected_ids() if i in self.by_id]
        open_ = [i for i in ids if i in self.live]
        ids = [i for i in ids if i not in self.live]
        if open_:
            self.say(f"Skipping {len(open_)} open session(s): close them first.")
        if not ids:
            self.say("Select one or more closed sessions to move.")
            return
        d = Gtk.FileChooserDialog(title="Move to which folder?", transient_for=self,
                                  action=Gtk.FileChooserAction.SELECT_FOLDER)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        d.add_button("Choose this folder", Gtk.ResponseType.OK)
        d.set_current_folder(self.by_id[ids[0]].get("cwd") or HOME)
        target = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
        d.destroy()
        if not target:
            return
        listing = "\n".join(f"  • {_esc(self.by_id[i]['title'][:70])}" for i in ids[:12])
        if not self.confirm(
                f"Move {len(ids)} session{'s' if len(ids) != 1 else ''} to "
                f"<b>{_esc(short_dir(target))}</b>?\n\n{listing}\n\n"
                "They will open in that folder from now on, and appear in /resume "
                "there. Your own files are not moved. You can move them back the same "
                "way.", "Move"):
            return
        self.move_files(ids, lambda s, live: rehome(s, target, live), "📁")

    def move_files(self, ids, fn, mark):
        """Move each session's files in the background: some are many gigabytes."""
        if getattr(self, "_moving", False):
            self.say("Still moving the last ones: try again when that has finished.")
            return
        self._moving = True
        todo = [self.by_id[i] for i in ids]

        def work():
            try:
                for s in todo:
                    try:                              # who is open is looked up for each one:
                        ok, msg = fn(s, live_sessions())     # you may open one meanwhile
                    except Exception as e:
                        ok, msg = False, str(e)
                    GLib.idle_add(self.say, f"  {mark if ok else '❌'} {s['title'][:60]} — {msg}")
            finally:
                self._moving = False
                GLib.idle_add(lambda: (self.reload(), False)[1])     # once, not forever
        threading.Thread(target=work, daemon=True).start()

    # ---- keys --------------------------------------------------------------------------

    def on_window_key(self, _w, ev):
        ctrl = ev.state & Gdk.ModifierType.CONTROL_MASK
        k = ev.keyval
        if k == Gdk.KEY_F11:
            self.toggle_fullscreen()
            return True
        if k == Gdk.KEY_Escape and self.searchbar.get_search_mode():
            self.searchbar.set_search_mode(False)     # first close what is on top
            return True
        if k == Gdk.KEY_Escape and self.pages.get_visible_child_name() == "chat":
            self.hide_chat()
            return True
        if k == Gdk.KEY_Escape and self.fullscreened and not self.searchbar.get_search_mode():
            self.unfullscreen()
            return True
        if ctrl and k in (Gdk.KEY_f, Gdk.KEY_F):
            self.search_btn.set_active(True)
            self.search.grab_focus()
            return True
        if ctrl and k in (Gdk.KEY_equal, Gdk.KEY_plus, Gdk.KEY_KP_Add):
            self.set_scale(self.scale_pct + 10)
            return True
        if ctrl and k in (Gdk.KEY_minus, Gdk.KEY_underscore, Gdk.KEY_KP_Subtract):
            self.set_scale(self.scale_pct - 10)
            return True
        if ctrl and k in (Gdk.KEY_0, Gdk.KEY_KP_0):
            self.set_scale(100)
            return True
        if ctrl and k in (Gdk.KEY_n, Gdk.KEY_N):
            self.on_new()
            return True
        if ctrl and k in (Gdk.KEY_r, Gdk.KEY_R):
            self.reload()
            return True
        if ctrl and k in (Gdk.KEY_q, Gdk.KEY_Q):
            self.save_ui()
            self.destroy()
            return True
        if isinstance(self.get_focus(), (Gtk.Editable, Gtk.TextView)):
            return False                              # typing in a box is never a search
        if self.pages.get_visible_child_name() == "chat":
            if ev.string and ev.string.isprintable() and not ctrl and self.chat.row.get_sensitive():
                self.chat.text.grab_focus()           # letters go to the reply, not to a search
                return self.chat.text.event(ev)
            return False
        return self.searchbar.handle_event(ev) if not self.search.has_focus() and \
            not ctrl and ev.string and ev.string.isprintable() and \
            k not in (Gdk.KEY_Return, Gdk.KEY_Delete) else False

    def on_header_click(self, _btn, ev):
        """Right-click a column heading: choose which columns to show."""
        if ev.button != 3:
            return False
        m = Gtk.Menu()
        for col in self.view.get_columns():
            if col.sb_name == "Session":
                continue
            it = Gtk.CheckMenuItem(label=col.sb_name)
            it.set_active(col.get_visible())
            it.connect("toggled", lambda i, c=col: (c.set_visible(i.get_active()), self.save_ui()))
            m.append(it)
        m.show_all()
        m.popup_at_pointer(ev)
        return True

    def on_list_click(self, view, ev):
        if ev.button == 1 and self.fam_mode() != "off":
            hit = view.get_path_at_pos(int(ev.x), int(ev.y))
            if hit and hit[1] is self.title_col and hit[2] < 26:
                sid = self.sort[hit[0]][C_ID]
                f = getattr(self, "_fam", {}).get(sid)
                if f and f[1] and (self.sort[hit[0]][C_TITLE_MK] or "").startswith(("▸ ", "▾ ")):
                    if ev.type == Gdk.EventType.BUTTON_PRESS:
                        self.fam_toggle(sid)
                    return True                       # a double click there never opens it
        if ev.button != 3:
            return False
        hit = view.get_path_at_pos(int(ev.x), int(ev.y))
        if hit:
            sel = view.get_selection()
            if not sel.path_is_selected(hit[0]):
                sel.unselect_all()
                sel.select_path(hit[0])
        self.context_menu().popup_at_pointer(ev)
        return True

    def context_menu(self):
        ids = [i for i in self.selected_ids() if i in self.by_id]
        m = Gtk.Menu()

        def add(label, cb, sensitive=True, menu=m, why=""):
            more = helptext.tip(label)               # shown when you hover over it
            if why and not sensitive:
                label += f"   ({why})"                # say why it can't be used
            it = Gtk.MenuItem(label=label)
            if more:
                it.set_tooltip_text(more)
            it.connect("activate", lambda *_: cb())
            it.set_sensitive(sensitive)
            menu.append(it)
            return it
        one = len(ids) == 1
        cl, oc = self.only_claude(ids), "Claude sessions only"
        open_ = one and ids[0] in self.live
        if open_:
            add("💬 Show as a chat here", lambda: self.show_chat(ids[0]))
            add("🖥 Show its terminal window", lambda: self.raise_one(ids[0]))
            add("✳ Show in the Claude app", lambda: self.show_in_app(ids[0]),
                bool(claude_link(self.live.get(ids[0]))), why="switch its phone connection on first"
                if cl else oc)
        else:
            add("Open", self.on_open, bool(ids))
        add("📖 Read conversation   Space", self.on_read, one)
        add("➕ New session here", lambda: self.on_new(self.by_id[ids[0]].get("cwd")), one)
        add("Rename…   F2", self.on_rename, one)
        allfav = ids and all(self.by_id[i]["fav"] for i in ids)
        add("Remove from favourites" if allfav else "⭐ Add to favourites   Ctrl+D",
            self.on_fav, bool(ids))
        gi_ = Gtk.MenuItem(label="Group")
        sub = Gtk.Menu()
        add("Let the local model choose", lambda: self.on_group(None), menu=sub)
        sub.append(Gtk.SeparatorMenuItem())
        for g in GROUPS:
            add(g, lambda g=g: self.on_group(g), menu=sub)
        gi_.set_submenu(sub)
        gi_.set_sensitive(bool(ids))
        m.append(gi_)
        m.append(Gtk.SeparatorMenuItem())
        add("🗑 Move to Bin (delete)   Delete", self.on_bin, bool(ids) and cl, why=oc)
        allarch = ids and all(self.by_id[i]["archived"] for i in ids)
        if allarch:
            add("Unarchive", self.on_archive, True)
        else:
            add("🗄 Archive (hide in Musterpoint)", self.on_archive, bool(ids))
            add("🗄 Archive and move its files out of Claude's list…", self.on_archive_files,
                bool(ids) and cl, why=oc)
        m.append(Gtk.SeparatorMenuItem())
        add("📝 Next message…", self.on_next, open_ and cl,
            why=oc if not cl else "select one open session" if not one else "open the session first")
        add("✉ Send a message to the open ones…", self.on_send,
            any(i in self.live for i in ids) and cl,
            why=oc if not cl else "none of these is open: open one first")
        add("🤝 Hand over and continue in a new session…", lambda: self.on_handover(), one and cl,
            why=oc if not cl else "select just one")
        add("▶ Pick up the next step it names…", lambda: self.on_pickup(), one and cl,
            why=oc if not cl else "select just one")
        add("🌳 Family tree…", self.on_family, one, why="select just one")
        if one and ids[0] in getattr(self, "_root", {}) and self.fam_mode() != "off":
            add("🌳 Show earlier parts in the list" if self.fam_folded(ids[0]) else
                "🌳 Fold earlier parts away", lambda: self.fam_toggle(ids[0]))
        add("Fork (open a copy to try another direction)", self.on_fork, one and cl,
            why=oc if not cl else "select just one")
        add("🧹 Safe to retire?", self.on_retire, one and cl,
            why=oc if not cl else "select just one")
        add("Export to Markdown…", self.on_export, one)
        add("Copy resume command", self.copy_resume, one)
        add("Move to folder…", self.on_move, bool(ids) and cl, why=oc)
        m.show_all()
        return m

    def _apply(self, ids, fn, msg):
        update_state(fn)
        self.say(msg)
        self.reload()

    def on_read(self):
        ids = [i for i in self.selected_ids() if i in self.by_id]
        if len(ids) != 1:
            self.say("Select one session to read.")
            return
        from .reader import Reader
        s = self.by_id[ids[0]]
        q = self.search.get_text().strip() if self.hits else ""
        r = Reader(self, s, on_open=lambda: (self.raise_one(s["id"]) if s["id"] in live_sessions()
                                             else self.launch([s["id"]])), say=self.say, find=q)
        r.show_all()

    def on_export(self):
        ids = [i for i in self.selected_ids() if i in self.by_id]
        if len(ids) != 1:
            return
        from .reader import Reader
        s = self.by_id[ids[0]]
        d = Gtk.FileChooserDialog(title="Save as Markdown", transient_for=self,
                                  action=Gtk.FileChooserAction.SAVE)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        d.add_button("Save", Gtk.ResponseType.OK)
        d.set_do_overwrite_confirmation(True)
        d.set_current_folder(os.path.join(HOME, "Documents") if os.path.isdir(os.path.join(HOME, "Documents")) else HOME)
        d.set_current_name(re.sub(r"[^\w .-]+", "", s["title"])[:60].strip() + ".md")
        path = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
        d.destroy()
        if not path:
            return
        self.say(f"  💾 saving {s['title'][:50]}…")

        def work():                                   # a big conversation takes a while
            try:
                export_markdown(s, path)
                msg = f"  💾 saved: {short_dir(path)}"
            except Exception as e:
                msg = f"  ❌ not saved: {e}"
            GLib.idle_add(self.say, msg)
        threading.Thread(target=work, daemon=True).start()

    def on_fork(self):
        ids = [i for i in self.selected_ids() if i in self.by_id]
        if len(ids) != 1:
            return
        s = self.by_id[ids[0]]
        if not self.confirm(f"Open a <b>copy</b> of “{_esc(s['title'][:60])}”?\n\nThe copy "
                            "remembers everything so far, but from here on it's a separate "
                            "session: the original stays exactly as it is.", "Fork"):
            return
        ok, msg = open_session(s, fork=True)
        if ok:
            family.expect(s["id"], "fork", self.sessions)
        self.say(f"  🍴 fork of {s['title'][:50]} — {msg}")

    # ---- one message to several open sessions ------------------------------------------

    READY_MADE = ["Please pause: write a note of where you are and what is left, then stop.",
                  "Please carry on.",
                  "Where are you up to? Answer in three lines, then wait.",
                  "List everything that is waiting on me, each with your default."]

    def on_send(self):
        ids = [i for i in self.selected_ids() if i in self.live and i in self.by_id]
        if not ids:
            self.say("Select one or more OPEN sessions (● open) first.")
            return
        d = Gtk.Dialog(title="Send a message", transient_for=self, modal=True,
                       use_header_bar=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        d.add_button("Send", Gtk.ResponseType.OK).get_style_context().add_class(
            "suggested-action")
        d.set_default_size(560, 420)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=16)
        l = Gtk.Label(xalign=0)
        l.set_line_wrap(True)
        l.set_markup("Typed into each session ticked below. One that is busy, is asking you "
                     "something or has half-typed text is <b>skipped</b>.")
        box.pack_start(l, False, False, 0)
        e = Gtk.Entry(placeholder_text="Your message")
        e.connect("activate", lambda *_: e.get_text().strip() and d.response(Gtk.ResponseType.OK))
        pick = Gtk.ComboBoxText()
        pick.append_text("Ready-made messages…")
        for t in self.READY_MADE:
            pick.append_text(t)
        pick.set_active(0)
        pick.connect("changed", lambda c: c.get_active() > 0
                     and e.set_text(self.READY_MADE[c.get_active() - 1]))
        box.pack_start(pick, False, False, 0)
        erow = Gtk.Box(spacing=6)
        erow.pack_start(e, True, True, 0)
        self._mic(erow, e)
        box.pack_start(erow, False, False, 0)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        lst = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        ticks = []
        for i in ids:
            c = Gtk.CheckButton(label=self.by_id[i]["title"][:70], active=True)
            lst.pack_start(c, False, False, 0)
            ticks.append((i, c))
        sw.add(lst)
        box.pack_start(sw, True, True, 0)
        d.get_content_area().pack_start(box, True, True, 0)
        d.show_all()
        ok = d.run() == Gtk.ResponseType.OK
        text, to = e.get_text().strip(), [i for i, c in ticks if c.get_active()]
        d.destroy()
        if ok and text and to:
            self.send_to(to, text)

    def send_to(self, ids, text):
        self.say(f"✉ sending to {len(ids)} session{'s' if len(ids) != 1 else ''}: {text[:70]}")

        def work():
            sent = 0
            for i in ids:
                lv = live_sessions().get(i)             # looked up fresh for each one
                ok, msg = handover.type_into(lv, text) if lv else (False, "no longer open")
                sent += ok
                t = self.by_id.get(i, {}).get("title", i[:8])
                GLib.idle_add(self.say, f"  {'✅' if ok else '⏭ skipped'} {t[:50]} — {msg}")
            GLib.idle_add(self.say, f"✉ sent to {sent} of {len(ids)}.")
        threading.Thread(target=work, daemon=True).start()

    # ---- hand over and continue --------------------------------------------------------

    def ask_handover(self, s, how, same, from_file=False):
        """One window for every way of handing over. Returns None, or
        {"file": path or "", "check": bool, "notes": text for part 2}."""
        d = Gtk.Dialog(title="Hand over and continue", transient_for=self, modal=True,
                       use_header_bar=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        go = d.add_button("Start", Gtk.ResponseType.OK)
        go.get_style_context().add_class("suggested-action")
        d.set_default_size(600, 440)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=16)

        def label(markup, parent=box):
            l = Gtk.Label(xalign=0)
            l.set_line_wrap(True)
            l.set_markup(markup)
            parent.add(l)
            return l
        label(f"<b>{_esc(s['title'][:80])}</b>\n<small>This session stays as it is. Part 2 opens in the "
              f"same folder with the same settings ({_esc(same)}), unless you choose others below.</small>")
        one = Gtk.RadioButton.new_with_label_from_widget(None, "Do it all for me")
        box.add(one)
        l1 = label(f"<small>The session {how} to write a full handover. Then part 2 opens, told to read it "
                   "and the old conversation, and waits for you. Keep Musterpoint open until it appears.</small>")
        l1.set_margin_start(26)
        chk = Gtk.CheckButton(label="Have a fresh session check the handover first")
        chk.set_active(self.check_hand.get_active())
        chk.set_margin_start(26)
        box.add(chk)
        pct = (context.read(s["path"]) or {}).get("pct") or 0
        three = Gtk.RadioButton.new_with_label_from_widget(one, "Have a fresh session write it from the "
                                                          "saved conversation")
        box.add(three)
        l3 = label("<small>For a session too full to write its own"
                   + (f" (this one is {round(pct)}% full)" if pct >= handover.FULL else "")
                   + ". The session itself isn't touched.</small>")
        l3.set_margin_start(26)
        two = Gtk.RadioButton.new_with_label_from_widget(one, "Use a handover file I already have")
        box.add(two)
        fc = Gtk.FileChooserButton(title="Choose its handover file", action=Gtk.FileChooserAction.OPEN)
        f = Gtk.FileFilter()
        f.set_name("Text files")
        for p in ("*.md", "*.txt"):
            f.add_pattern(p)
        fc.add_filter(f)
        fc.set_margin_start(26)
        box.add(fc)
        rc = Gtk.CheckButton(label="Show part 2 in the Claude app (Remote Control)")
        for w in (one, chk, three, two, rc):
            w.set_tooltip_text(helptext.tip(w.get_label()))
        rc.set_active(remote_default())
        box.add(rc)
        now = handover.settings_of(s["path"])
        mrow = Gtk.Box(spacing=8)
        mrow.add(Gtk.Label(label="Part 2 runs on"))
        mod = Gtk.ComboBoxText()
        mod.append("", "the same model" + (f" ({short_model(now['model'])})" if now["model"] else ""))
        for m in MODELS:
            mod.append(m, m.capitalize())
        mod.set_active_id("")
        mrow.add(mod)
        mrow.add(Gtk.Label(label="with effort"))
        eff = Gtk.ComboBoxText()
        eff.append("", "the same" + (f" ({now['effort']})" if now["effort"] else ""))
        for e in EFFORTS:
            eff.append(e, e)
        eff.set_active_id("")
        mrow.add(eff)
        ultra = Gtk.CheckButton(label="UltraCode")
        ultra.set_tooltip_text(helptext.tip("UltraCode"))
        mrow.add(ultra)
        for w in (mod, eff):
            w.set_tooltip_text(helptext.tip("Part 2 runs on"))
        box.add(mrow)
        label("Anything to add for part 2? (optional)")
        tv = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=8, right_margin=8,
                          top_margin=6, bottom_margin=6)
        sw = Gtk.ScrolledWindow()
        sw.set_size_request(-1, 70)
        sw.add(tv)
        row = Gtk.Box(spacing=6)
        row.pack_start(sw, True, True, 0)
        self._mic(row, tv)
        box.add(row)

        def update(*_):
            fc.set_sensitive(two.get_active())
            chk.set_sensitive(one.get_active())
            go.set_sensitive(not two.get_active() or bool(fc.get_filename()))
        for w in (one, two, three):
            w.connect("toggled", update)
        fc.connect("file-set", lambda *_: (two.set_active(True), update()))
        two.set_active(from_file)
        if not from_file and pct >= handover.FULL:
            three.set_active(True)
        update()
        d.get_content_area().pack_start(box, True, True, 0)
        d.show_all()
        ok = d.run() == Gtk.ResponseType.OK
        b = tv.get_buffer()
        out = {"file": fc.get_filename() or "" if two.get_active() else "",
               "check": chk.get_active() and one.get_active(), "rescue": three.get_active(),
               "remote": rc.get_active(), "model": mod.get_active_id() or "",
               "effort": eff.get_active_id() or "", "ultracode": ultra.get_active(),
               "notes": claims.clean(b.get_text(b.get_start_iter(), b.get_end_iter(), False), 20000)}
        d.destroy()
        return out if ok else None

    def on_handover(self, from_file=False):
        ids = [i for i in self.selected_ids() if i in self.by_id]
        if len(ids) != 1:
            self.say("Select one session to hand over.")
            return
        s = self.by_id[ids[0]]
        pend = load_state()["handovers"].get(s["id"])
        if pend and pend.get("failed"):
            what = ("couldn't be asked for its handover" if pend.get("stage") == "ask" else
                    "couldn't get a fresh session to write its handover" if pend.get("stage") == "rescue"
                    else "has its handover, but part 2 didn't open")
            if self.confirm(f"“{_esc(s['title'][:60])}” {what}:\n{_esc(pend['failed'])}"
                            "\n\nNothing is lost. Try again?", "Try again"):
                self.hand_again(s["id"])
            return
        if pend and pend.get("phase") == "checking":
            if self.confirm(f"A fresh session is checking the handover of “{_esc(s['title'][:60])}”.\n\n"
                            "Open part 2 now, without waiting for the check?", "Open part 2 now"):
                update_state(lambda st: st["handovers"].get(s["id"], {}).update(
                    check=False, phase=""))
            return
        if pend:
            if self.confirm(f"“{_esc(s['title'][:60])}” is already being handed over.\n\n"
                            "Stop waiting for it? Nothing is deleted.", "Stop waiting"):
                self.hand_stop(s["id"])
            return
        o = handover.settings_of(s["path"])
        same = " · ".join(v for v in (o["model"], o["effort"], o["permission"]) if v) or "defaults"
        how = "will be asked" if s["id"] in self.live else "is closed, so it will be reopened and asked"
        a = self.ask_handover(s, how, same, from_file)
        if not a:
            return
        if a["file"]:
            self.continue_from(s, a["file"], a["notes"], remote=a.get("remote"),
                               model=a.get("model"), effort=a.get("effort"), ultracode=a.get("ultracode"))
            return
        path = handover.new_file(s)
        if a.get("rescue"):
            update_state(lambda st: st["handovers"].__setitem__(
                s["id"], {"path": path, "asked": time.time(), "since": time.time(), "phase": "rescue",
                          "check": False, "notes": a["notes"], "remote": a.get("remote"),
                          "model": a.get("model"), "effort": a.get("effort"), "ultracode": a.get("ultracode")}))
            self.hand_rescue(s["id"])
            return
        update_state(lambda st: st["handovers"].__setitem__(
            s["id"], {"path": path, "asked": time.time(), "since": time.time(), "phase": "queued",
                      "check": a["check"], "notes": a["notes"], "remote": a.get("remote"),
                      "model": a.get("model"), "effort": a.get("effort"), "ultracode": a.get("ultracode")}))
        self.say(f"  🤝 asking {s['title'][:50]} for its handover…")
        self.ask_handovers(live_sessions())
        self.show_details()

    def ask_handovers(self, live):
        """Ask each session in the queue, as soon as it is free. Nothing is ever dropped: it
        stays in the queue, with the reason, until it is asked or you stop it."""
        todo = [(sid, h) for sid, h in load_state()["handovers"].items()
                if h.get("phase") == "queued" and not h.get("failed") and sid in self.by_id]
        for sid, h in [x for x in todo if x[1].get("why") == handover.UNSENT]:
            lv = live.get(sid)                        # waits for Clear it and ask again
            pane = handover.core._pane(lv) if lv else ""
            if pane and handover.ours_in_box(pane):
                todo.remove((sid, h))
            elif lv and lv["status"] in WORKING:      # you pressed Enter in its window
                self.hand_note(sid, phase="", asked=time.time(), why="")
                todo.remove((sid, h))
            else:
                self.hand_note(sid, why="")
        for sid, h in todo:
            lv = live.get(sid)
            why = ("it is working" if lv and lv["status"] in WORKING else
                   "it is asking you something: answer it first" if lv and lv["status"] == "waiting" else "")
            if why:
                self.hand_note(sid, why=why)
        todo = [(sid, h) for sid, h in todo if sid not in live or live[sid]["status"] not in
                WORKING + ("waiting",)]
        self.show_hands(live)
        if not todo or getattr(self, "_asking", False):
            return
        self._asking = True

        def work():
            try:
                for sid, h in todo:
                    self.ask_one(dict(self.by_id[sid]), h)
            except Exception as e:
                GLib.idle_add(self.say, f"  ❌ handover: {e}")
            finally:
                self._asking = False
                GLib.idle_add(lambda: (self.show_hands(), self.show_details(), False)[2])
        threading.Thread(target=work, daemon=True).start()

    def ask_one(self, s, h):
        """(in the background) Ask one session; two windows can't both do it."""
        sid, mine = s["id"], []

        def take(st):
            e = st["handovers"].get(sid)
            if e and e.get("phase") == "queued" and not e.get("failed"):
                e.update(phase="asking", asked=time.time())
                mine.append(1)
        update_state(take)
        if not mine:
            return
        live = live_sessions()
        stop = handover.never(s, live.get(sid))
        try:
            ok, msg = (False, stop) if stop else handover.start(s, live, h["path"])[:2]
        except Exception as e:
            ok, msg = False, str(e)

        def put(st):
            e = st["handovers"].get(sid)
            if not e or e.get("phase") != "asking":
                return                                # you stopped it meanwhile
            if ok:
                e.update(phase="", asked=time.time(), why="")
            elif sid in live and not stop:
                e.update(phase="queued", why=msg)     # busy just now: later
            else:
                e.update(phase="queued", failed=msg, stage="ask")
        update_state(put)
        if ok or stop or sid not in live:
            GLib.idle_add(self.say, f"  {'✅' if ok else '❌'} {s['title'][:50]} — {msg}")

    def queued_row(self, sid, h, t, lv, stop):
        """What a handover still waiting to be asked says, from how the session is now."""
        mins = int((time.time() - h.get("since", h.get("asked", time.time()))) // 60)
        waited = f" Waited {mins} min so far." if mins >= 1 else ""
        now = ("Ask now", lambda: self.hand_now(sid))
        if lv and lv["status"] in WORKING:
            return (f"⏳ {t}: waiting. This session is working right now; it will be asked for its "
                    f"handover as soon as it finishes.{waited}", [now, stop])
        if lv and lv["status"] == "waiting":
            return (f"⏳ {t}: waiting. It is asking you something in its window: answer it there, "
                    f"then it will be asked for its handover.{waited}", [now, stop])
        if h.get("why") == handover.UNSENT:
            return (f"⚠ {t}: an earlier handover request from Musterpoint is still in the session's "
                    "input box, unsent. Clear it, and the session is asked again.",
                    [("Clear it and ask again", lambda: self.hand_unsent(sid, False)), stop])
        return (f"⏳ {t}: about to be asked for its handover"
                + (f". Last try: {h['why']}" if h.get("why") else "") + "." + waited, [now, stop])

    def hand_rescue(self, sid):
        """Open the fresh session that writes the handover from the saved conversation."""
        s, h = self.by_id.get(sid), load_state()["handovers"].get(sid)
        if not s or not h:
            return
        try:
            ok, msg = handover.start_rescue(s, h["path"], model=h.get("model"))
        except Exception as e:
            ok, msg = False, str(e)
        update_state(lambda st: st["handovers"].get(sid, {}).update(
            {"asked": time.time()} if ok else {"failed": msg or "unknown reason", "stage": "rescue"}))
        self.say(f"  {'🛟' if ok else '❌'} {s['title'][:50]}: a fresh session is writing its handover "
                 f"from the saved conversation — {msg}")
        self.show_hands()
        self.show_details()

    def hand_now(self, sid):
        """Try asking straight away, instead of at the next check."""
        lv = live_sessions().get(sid)
        if lv and lv["status"] in WORKING + ("waiting",):
            self.say(f"  ⏳ {self.by_id.get(sid, {}).get('title', sid[:8])[:50]}: still "
                     + ("working" if lv["status"] in WORKING else "asking you something")
                     + "; it will be asked as soon as it is free")
        self.hand_note(sid, why="")
        self.ask_handovers(live_sessions())

    def hand_unsent(self, sid, send):
        """Send, or take back out, our request that is sitting unsent in its box."""
        lv = live_sessions().get(sid)
        t = self.by_id.get(sid, {}).get("title", sid[:8])[:50]
        if not lv:
            self.say(f"  ❌ {t}: it isn't open any more")
            return

        def work():
            try:
                ok, msg = (handover.send_unsent if send else handover.clear_unsent)(lv)
            except Exception as e:
                ok, msg = False, str(e)

            def put(st):
                e = st["handovers"].get(sid)
                if e and ok:
                    e.update(why="", **({"phase": "", "asked": time.time()} if send else {}))
            update_state(put)
            GLib.idle_add(lambda: (self.say(f"  {'✅' if ok else '❌'} {t}: request {msg}"),
                                   self.show_hands(), False)[2])
        threading.Thread(target=work, daemon=True).start()

    def hand_note(self, sid, **what):
        h = load_state()["handovers"].get(sid, {})
        if any(h.get(k) != v for k, v in what.items()):
            update_state(lambda st: st["handovers"][sid].update(what) if sid in st["handovers"] else None)

    def hand_stop(self, sid):
        update_state(lambda st: st["handovers"].pop(sid, None))
        self.say(f"  🤝 no longer waiting for {self.by_id.get(sid, {}).get('title', sid[:8])[:50]}")
        self.show_hands()
        self.show_details()

    def hand_again(self, sid):
        """Try the step that failed once more."""
        def put(st):
            h = st["handovers"].get(sid)
            if h:
                h.pop("failed", None)
                stage = h.pop("stage", "")
                if stage == "ask":
                    h.update(phase="queued", why="")
                again.append(stage)
        again = []
        update_state(put)
        if again == ["rescue"]:
            self.hand_rescue(sid)
        self.check_handovers(live_sessions())
        self.show_details()

    def hand_ask_again(self, sid):
        """It stopped without finishing the file: ask for it once more."""
        update_state(lambda st: st["handovers"][sid].update(phase="queued", why="", since=time.time())
                     if sid in st["handovers"] else None)
        self.ask_handovers(live_sessions())
        self.show_details()

    def hand_skip(self, sid):
        update_state(lambda st: st["handovers"].get(sid, {}).update(check=False, phase=""))
        self.check_handovers(live_sessions())
        self.show_details()

    def hand_end(self, sid, text):
        """Show how a handover ended, until you dismiss it."""
        self.hand_done = [x for x in self.hand_done if x[0] != sid][-4:] + [(sid, text)]
        self.show_hands()

    def hand_rows(self, live):
        """[(text, [(button, action)])] for every handover under way."""
        rows = []
        for sid, h in load_state()["handovers"].items():
            t = f"“{self.by_id.get(sid, {}).get('title', sid[:8])[:50]}”"
            stop = ("Stop", lambda sid=sid: self.hand_stop(sid))
            phase, lv = h.get("phase"), live.get(sid)
            if sid not in self.by_id:
                rows.append((f"🤝 {t}: its conversation can't be found just now (an unplugged drive?)", [stop]))
            elif h.get("failed"):
                what = {"ask": "couldn't be asked", "rescue": "the fresh session that writes the handover "
                        "didn't open"}.get(h.get("stage"), "part 2 didn't open")
                rows.append((f"❌ {t}: {what}. {h['failed']}",
                             [("Try again", lambda sid=sid: self.hand_again(sid)), stop]))
            elif phase == "queued":
                rows.append(self.queued_row(sid, h, t, lv, stop))
            elif phase == "rescue":
                rows.append((f"🛟 {t}: a fresh session (“Handover writer”) is writing its handover from the "
                             f"saved conversation ({handover.ready(h['path'])[1] or 'done'}). Part 2 opens "
                             "when it is finished. If that session has gone, start it again.",
                             [("Start it again", lambda sid=sid: self.hand_rescue(sid)), stop]))
            elif phase == "checking":
                rows.append((f"🔎 {t}: handover written. A fresh session is checking it, then part 2 opens",
                             [("Open part 2 now", lambda sid=sid: self.hand_skip(sid)), stop]))
            elif phase == "asking" and time.time() - h["asked"] < 90:
                rows.append((f"✉ {t}: asking for its handover…", [stop]))
            elif (not lv or lv["status"] == "idle") and time.time() - h["asked"] > 90 \
                    and not handover.ready(h["path"])[0] and "settle" not in handover.ready(h["path"])[1]:
                rows.append((f"❔ {t}: has stopped, but its handover isn't finished "
                             f"({handover.ready(h['path'])[1]})",
                             [("Ask again", lambda sid=sid: self.hand_ask_again(sid)), stop]))
            elif lv and lv["status"] == "waiting":
                rows.append((f"⏳ {t}: is asking you something before it can finish its handover", [stop]))
            else:
                rows.append((f"✍ {t}: writing its handover. Part 2 opens when it is finished", [stop]))
        for sid, text in self.hand_done:
            rows.append((text, [("Dismiss", lambda sid=sid: (
                setattr(self, "hand_done", [x for x in self.hand_done if x[0] != sid]),
                self.show_hands()))]))
        return rows

    def show_hands(self, live=None):
        rows = self.hand_rows(self.live if live is None else live)
        sig = [(t, [b for b, _f in bs]) for t, bs in rows]
        if sig == self._hand_sig:
            return
        self._hand_sig = sig
        for c in self.hand_box.get_children():
            c.destroy()
        for text, buttons in rows:
            row = Gtk.Box(spacing=8, margin_start=12, margin_end=8, margin_top=4, margin_bottom=4)
            l = Gtk.Label(xalign=0, label=text)
            l.set_line_wrap(True)
            row.pack_start(l, True, True, 0)
            for name, fn in reversed(buttons):
                b = self._btn(name, None, "", fn)
                b.set_valign(Gtk.Align.CENTER)
                row.pack_end(b, False, False, 0)
            row.show_all()
            self.hand_box.add(row)
        self.hand_box.set_visible(bool(rows))

    def continue_from(self, s, path, notes="", remote=None, model=None, effort=None, ultracode=False):
        bad = handover.usable(path)
        if bad:
            self.say(f"  ❌ {bad}: {path}")
            return
        ok, msg = handover.go_on(s, path, notes, mine=True, remote=remote, model=model, effort=effort,
                                 ultracode=ultracode)
        if ok:
            family.expect(s["id"], "handover", self.sessions, path)
        self.say(f"  {'🤝' if ok else '❌'} {s['title'][:50]}: part 2 — {msg}")
        self.hand_end(s["id"], f"{'✅' if ok else '❌'} “{s['title'][:50]}”: part 2 "
                      + ("has opened" if ok else f"didn't open. {msg}"))

    def check_handovers(self, live):
        """Open part 2 for each handover that is complete and whose session has stopped."""
        self.ask_handovers(live)
        for sid, h in load_state()["handovers"].items():
            s = self.by_id.get(sid)
            if s and not h.get("failed") and h.get("phase") == "" and h.get("asked") \
                    and not handover.ready(h["path"])[0] and handover.said_too_long(s["path"], h["asked"]):
                # too full to take even the request: a fresh session writes it instead
                done = []

                def switch(st, sid=sid):
                    e = st["handovers"].get(sid)
                    if e and e.get("phase") == "" and not e.get("failed"):
                        e.update(phase="rescue", check=False)
                        done.append(1)
                update_state(switch)
                if done:
                    self.say(f"  🛟 {s['title'][:50]} answered “Prompt is too long”: it is too full to write "
                             "its handover, so a fresh session will write it from the saved conversation")
                    self.hand_rescue(sid)
                continue
            if h.get("phase") == "opening":           # Musterpoint stopped while opening part 2
                if time.time() - h.get("asked", 0) > 120:
                    update_state(lambda st, sid=sid: st["handovers"].get(sid, {}).update(
                        failed="Musterpoint stopped while opening part 2. Look for it first; "
                               "if it isn't there, try again", stage="open", phase=""))
                continue
            if not s or h.get("failed") or h.get("phase") == "queued" or (
                    h.get("phase") != "rescue" and sid in live and live[sid]["status"] != "idle"):
                continue                              # working, or stopped at a question (a fresh
                                                      # session writing it needn't wait for that)
            if not handover.ready(h["path"])[0]:
                continue
            if h.get("phase") == "checking":
                r = handover.check_result(h["path"])
                if not r:
                    continue
                self.say(f"  🔎 {s['title'][:50]}: handover checked, "
                         + ("nothing missing" if r[0] == "complete" else "things added") + f" — {r[1][:100]}")
            elif h.get("check"):
                once = []

                def begin(st, sid=sid):
                    e = st["handovers"].get(sid)
                    if e and not e.get("phase"):
                        e["phase"] = "checking"
                        once.append(1)
                update_state(begin)
                if once:
                    try:
                        ok, msg = handover.start_check(s, h["path"], model=h.get("model"))
                    except Exception as e:
                        ok, msg = False, str(e)
                    self.say(f"  {'🔎' if ok else '❌'} {s['title'][:50]}: a fresh session is checking "
                             f"the handover — {msg}")
                    if not ok:                        # no check, but never a stuck handover
                        update_state(lambda st, sid=sid: st["handovers"].get(sid, {}).update(
                            check=False, phase=""))
                continue
            mine = []                                   # taken once, even with two windows open

            def take(st):
                e = st["handovers"].get(sid)
                if e and e.get("phase") != "opening":
                    e.update(phase="opening", asked=time.time())
                    mine.append(1)
            update_state(take)
            if mine:
                try:                                  # whatever goes wrong, it isn't forgotten
                    ok, msg = handover.go_on(s, h["path"], h.get("notes") or "", remote=h.get("remote"),
                                             model=h.get("model"), effort=h.get("effort"),
                                             ultracode=h.get("ultracode"))
                except Exception as e:
                    ok, msg = False, str(e)
                if ok:
                    family.expect(sid, "handover", self.sessions, h["path"])
                    update_state(lambda st: st["handovers"].pop(sid, None))
                if not ok:                            # keep it, with a way to try again
                    update_state(lambda st: st["handovers"].__setitem__(
                        sid, dict(h, failed=msg or "unknown reason", stage="open")))
                else:
                    self.hand_end(sid, f"✅ “{s['title'][:50]}”: part 2 has opened in a new window")
                self.say(f"  {'🤝' if ok else '❌'} {s['title'][:50]}: part 2 — {msg}. "
                         f"Handover: {h['path']}")
        self.show_hands(live)

    # ---- pick up the next step --------------------------------------------------------

    def on_pickup(self, sid=None):
        """Offer what the session's last message says to do next. Nothing starts without Yes."""
        ids = [sid] if sid else [i for i in self.selected_ids() if i in self.by_id]
        s = self.by_id.get(ids[0]) if len(ids) == 1 else None
        if not s:
            self.say("Select one session first.")
            return
        steps = pickup.steps(s)
        d = Gtk.Dialog(title="Pick up the next step", transient_for=self, modal=True, use_header_bar=True)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        d.set_default_size(640, 380)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=16)

        def label(markup):
            l = Gtk.Label(xalign=0)
            l.set_line_wrap(True)
            l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            l.set_selectable(True)
            l.set_can_focus(False)
            l.set_markup(markup)
            return l
        box.add(label(f"<b>{_esc(s['title'][:80])}</b>"))
        go, picks = None, []
        if not steps:
            box.add(label("Its last message doesn't name a next step Musterpoint can read.\n"
                          "<small>It looks for a command, or a line like “Read /folder/HANDOVER.md”.</small>"))
        else:
            go = d.add_button("Yes", Gtk.ResponseType.OK)
            go.get_style_context().add_class("suggested-action")
            box.add(label("Its last message says to do this. Nothing happens until you press the button."))
        for st in steps:
            r = Gtk.RadioButton.new_from_widget(picks[0][0] if picks else None)
            o = None if st["kind"] == "type" else pickup.options(s, st)
            what = ("Type this in a new terminal. <b>It won't run until you press Enter there</b>"
                    if o is None else "Start a new session with this command")
            where = short_dir(o["cwd"] if o else st["cwd"])
            msg, bad = (st["show"], "") if o is None else pickup.command(o)
            r.set_sensitive(not bad)
            shown = label(f"{what}\n<small>in {_esc(where)}</small>\n<tt>{_esc(msg)}</tt>"
                        + (f"\n{_esc(bad)}" if bad else "")
                        + ("\n<small>The session can also be reached from your phone "
                           "(Remote Control)</small>" if o and o.get("remote") else "")
                        + ("\n⚠ <b>It turns off Claude's permission checks</b>"
                           if pickup.skips_checks(st) else ""))
            shown.set_selectable(False)               # so that clicking it picks the option
            r.add(shown)
            box.add(r)
            picks.append((r, st, o))
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.add(box)
        d.get_content_area().pack_start(sw, True, True, 0)

        def update(*_):
            st = next(x for r, x, _o in picks if r.get_active())
            go.set_sensitive(any(r.get_active() and r.get_sensitive() for r, _x, _o in picks))
            go.set_label("Open the terminal" if st["kind"] == "type" else "Start it")
        for r, _st, _o in picks:
            r.connect("toggled", lambda r: r.get_active() and update())
        if picks:
            update()
        d.show_all()
        ok = d.run() == Gtk.ResponseType.OK
        st, shown_o = next(((x, o) for r, x, o in picks if r.get_active()), (None, None))
        d.destroy()
        if not ok or not st:
            return
        try:
            done, msg = pickup.do(s, st, opts=shown_o)
        except Exception as e:
            done, msg = False, str(e)
        if done and st["kind"] == "read":
            family.expect(s["id"], "handover", self.sessions, st["file"])
        self.say(f"  {'▶' if done else '❌'} {s['title'][:50]}: next step — {msg}")
        self.hand_end(s["id"], f"{'✅' if done else '❌'} “{s['title'][:50]}”: " + (
            ("the command is typed in a new terminal. Press Enter there to run it"
             if st["kind"] == "type" else "a new session has opened with its next step")
            if done else f"the next step didn't start. {msg}"))

    # ---- the family tree -----------------------------------------------------------------

    def go_to(self, sid):
        """Select a session in the list, whichever view is showing."""
        s = self.by_id.get(sid)
        if not s:
            self.say("That session isn't here any more (binned, or on an unplugged drive).")
            return
        if self.pages.get_visible_child_name() == "chat":
            self.pages.set_visible_child_name("list")
        if self.agent not in ("all", agents.agent_of(s)):
            self.set_agent("all")
            self.fill_header()
        want = "archived" if s["archived"] else "all"
        for r in self.nav.get_children():
            if r.key == want:
                self.nav.select_row(r)
        sel = self.view.get_selection()
        for row in self.sort:
            if row[C_ID] == sid:
                sel.unselect_all()
                sel.select_iter(row.iter)
                self.view.scroll_to_cell(row.path, None, True, 0.4, 0)
                return
        self.say("It is hidden by the current search or by “Show very short sessions”.")

    def _family_button(self, text, sid):
        b = Gtk.Button(relief=Gtk.ReliefStyle.NONE)
        l = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        l.set_markup(f"<small>{text} <b>{_esc(self.by_id.get(sid, {}).get('title', 'a session no longer here')[:60])}</b></small>")
        b.add(l)
        b.connect("clicked", lambda *_: self.go_to(sid))
        return b

    def show_family(self):
        for c in self.d_family.get_children():
            c.destroy()
        ids = self.selected_ids()
        if len(ids) != 1 or ids[0] not in self.by_id:
            return
        st = load_state()
        p = family.parent(ids[0], st)
        if p:
            how = (family._data(st)["links"][ids[0]]).get("how")
            self.d_family.add(self._family_button("← " + family.HOW.get(how, "Continues"), p))
        for c in family.children(ids[0], st)[:6]:
            self.d_family.add(self._family_button("→ Continued in", c))
        self.d_family.show_all()

    def on_family(self):
        ids = [i for i in self.selected_ids() if i in self.by_id]
        if len(ids) != 1:
            return
        sid = ids[0]
        d = Gtk.Dialog(title="Family tree", transient_for=self, modal=False, use_header_bar=True)
        d.set_default_size(560, 420)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=16)
        rows = family.tree(sid)
        if len(rows) == 1:
            box.add(Gtk.Label(xalign=0, label="No earlier or later parts are known for this session."))
        else:
            top = Gtk.Label(xalign=0)
            top.set_markup("<b>This family, oldest first</b>  <small>(● is this session; click one to go to it)</small>")
            box.add(top)
        for depth, x in rows:
            b = self._family_button(("● " if x == sid else "") + ("↳" if depth else ""), x)
            b.set_margin_start(22 * min(depth, 8))
            box.add(b)
        box.add(Gtk.Separator(margin_top=8, margin_bottom=8))
        head = Gtk.Label(xalign=0)
        head.set_line_wrap(True)
        head.set_markup("<b>Is this a later part of another session?</b>\n<small>For example, part 2 after "
                        "a handover. Musterpoint links part 2s and copies by itself; use this for ones it "
                        "missed. Pick the earlier session, or “Not a later part”.</small>")
        box.add(head)
        find = Gtk.SearchEntry(placeholder_text="Find the earlier session by its name or folder")
        box.add(find)
        lst = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        lst.set_activate_on_single_click(True)
        me = self.by_id[sid]
        here = lambda x: x.get("cwd") == me.get("cwd")
        older = sorted((x for x in self.sessions if x["id"] != sid and x["mtime"] <= me["mtime"] + 3600),
                       key=lambda x: (not here(x), -x["mtime"]))      # same folder first, newest first
        choices = [("", "Not a later part of any session", "")] + [
            (x["id"], x["title"], f"{short_dir(x.get('cwd') or '')} · {ago(x['mtime'])}") for x in older[:400]]
        now = family.parent(sid) or ""
        for pid, title, where in choices:
            r = Gtk.ListBoxRow()
            r.pid, r.words = pid, f"{title} {where}".lower()
            l = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, margin=6)
            r.mk = f"<b>{_esc(title[:70])}</b>" + (f"  <small><span alpha='60%'>{_esc(where)}</span></small>"
                                                   if where else "")
            l.set_markup(("✓ " if pid == now else "") + r.mk)
            r.add(l)
            lst.add(r)
        lst.set_filter_func(lambda r: not find.get_text().strip() or all(
            w in r.words for w in find.get_text().lower().split()))
        find.connect("search-changed", lambda *_: lst.invalidate_filter())
        msg = Gtk.Label(xalign=0)
        msg.set_line_wrap(True)

        def chosen(_l, r):
            bad = family.link(sid, r.pid) if r.pid else (family.unlink(sid) or "")
            msg.set_text(f"Not saved: {bad}" if bad else ("Saved: this is now a later part of “"
                                                          + self.by_id[r.pid]["title"][:60] + "”." if r.pid
                                                          else "Saved: not a later part of anything."))
            linked = family.parent(sid) or ""          # what is really saved now
            for row in lst.get_children():
                row.get_child().set_markup(("✓ " if row.pid == linked else "") + row.mk)
            self._dst = (0, None)
            self.show_family()
            self.restyle_families()
        lst.connect("row-activated", chosen)
        pick = Gtk.ScrolledWindow()                   # a plain list: no empty space above it
        pick.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        pick.set_min_content_height(220)
        pick.add(lst)
        frame = Gtk.Frame()
        frame.add(pick)
        box.add(frame)
        box.add(msg)
        sw = Gtk.ScrolledWindow()
        sw.add(box)
        d.get_content_area().pack_start(sw, True, True, 0)
        d.set_default_size(620, 560)
        d.show_all()
        return d

    def on_family_find(self):
        self.say("🌳 looking for sessions that continue older ones (the first time reads every "
                 "conversation and can take a few minutes)…")

        def work():
            try:
                found = family.look(self.sessions)
            except Exception as e:
                GLib.idle_add(self.say, f"  ❌ couldn't look: {e}")
                return
            GLib.idle_add(lambda: (self.show_suggestions(found), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def after_family(self):
        n = len(family.waiting(self.sessions))
        if n:
            self.say(f"🌳 {n} possible family links: see Needs you, or the menu.")
        if self.view_key == "needs" and not self.typing_answer():
            self.render_needs()

    def show_suggestions(self, found):
        if not found:
            self.say("🌳 no new links to suggest.")
            return
        d = Gtk.Dialog(title="Possible family links", transient_for=self, modal=False,
                       use_header_bar=True)
        d.set_default_size(680, 520)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=14)
        box.add(Gtk.Label(xalign=0, label="Surest first. Nothing is linked until you press Yes."))
        name = lambda i: self.by_id.get(i, {}).get("title", i[:8])[:60]
        for c, p, why in found[:60]:
            card = Gtk.Box(spacing=8)
            card.get_style_context().add_class("sb-card")
            l = Gtk.Label(xalign=0)
            l.set_line_wrap(True)
            l.set_markup(f"Is <b>{_esc(name(c))}</b>\na later part of <b>{_esc(name(p))}</b>?\n"
                         f"<small>{_esc(why)}</small>")
            card.pack_start(l, True, True, 0)

            def answer(yes, c=c, p=p, card=card):
                bad = family.link(c, p) if yes else family.refuse(c, p)
                if yes and not bad:
                    self.restyle_families()
                if bad:
                    self.say(f"  ❌ not linked: {bad}")
                card.destroy()
                self._dst = (0, None)
                self.show_family()
            card.pack_end(self._btn("No", None, "", lambda a=answer: a(False)), False, False, 0)
            card.pack_end(self._btn("Yes", None, "", lambda a=answer: a(True), "suggested-action"),
                          False, False, 0)
            box.add(card)
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.add(box)
        d.get_content_area().pack_start(sw, True, True, 0)
        d.show_all()
        self._suggest_dialog = d
        return d

    def on_rename(self):
        ids = [i for i in self.selected_ids() if i in self.by_id]
        if len(ids) != 1:
            return
        s = self.by_id[ids[0]]
        d = Gtk.Dialog(title="Rename", transient_for=self, modal=True, use_header_bar=True)
        e = Gtk.Entry(text=s["title"], activates_default=True, width_chars=50, margin=14)
        d.get_content_area().add(e)
        d.add_button("Use Claude's name", 2)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        ok = d.add_button("Rename", Gtk.ResponseType.OK)
        ok.get_style_context().add_class("suggested-action")
        d.set_default_response(Gtk.ResponseType.OK)
        d.show_all()
        r = d.run()
        new = e.get_text().strip()
        d.destroy()
        sid = s["id"]
        if r == Gtk.ResponseType.OK and new:
            self._apply(ids, lambda st: st["names"].__setitem__(sid, new), f"  ✏ renamed to: {new}")
        elif r == 2:
            self._apply(ids, lambda st: st["names"].pop(sid, None),
                        f"  ✏ back to Claude's name: {s['claude_title']}")

    def on_fav(self):
        ids = [i for i in self.selected_ids() if i in self.by_id]
        if not ids:
            return
        on = not all(self.by_id[i]["fav"] for i in ids)

        def fn(st):
            f = set(st["fav"])
            f.update(ids) if on else f.difference_update(ids)
            st["fav"] = sorted(f)
        self._apply(ids, fn, f"  ⭐ {'added to' if on else 'removed from'} favourites: {len(ids)}")

    def on_archive(self):
        ids = [i for i in self.selected_ids() if i in self.by_id]
        if not ids:
            return
        on = not all(self.by_id[i]["archived"] for i in ids)

        away = [i for i in ids if self.by_id[i].get("in_archive")] if not on else []
        if away:
            self.move_files(away, lambda s, _live: (lambda ok, msg: (
                ok, "files moved back into Claude's list" if ok else msg))(
                    *unarchive_files(s["id"])), "🗄")

        def fn(st):
            a = set(st["archived"])
            a.update(ids) if on else a.difference_update(ids)
            st["archived"] = sorted(a)
        self._apply(ids, fn, f"  🗄 {'archived' if on else 'unarchived'}: {len(ids)}")

    def on_archive_files(self):
        ids = [i for i in self.selected_ids() if i in self.by_id and i not in self.live
               and not self.by_id[i].get("in_archive")]
        if not ids:
            self.say("Select closed sessions to archive (open ones need closing first).")
            return
        listing = "\n".join(f"  • {_esc(self.by_id[i]['title'][:70])}" for i in ids[:12])
        if not self.confirm(
                f"Archive {len(ids)} session{'s' if len(ids) != 1 else ''} and move "
                f"{'their' if len(ids) != 1 else 'its'} files to "
                f"<b>{_esc(short_dir(ARCHIVE))}</b>?\n\n{listing}\n\n"
                "They leave Claude's own /resume list, but stay readable and searchable "
                "in Musterpoint (Archived). Opening or Unarchive moves them back.",
                "Archive and move"):
            return
        self.move_files(ids, archive_files, "🗄")

    def on_group(self, g):
        ids = [i for i in self.selected_ids() if i in self.by_id]

        def fn(st):
            for i in ids:
                if g:
                    st["group"][i] = g
                else:
                    st["group"].pop(i, None)
        self._apply(ids, fn, f"  🏷 {len(ids)} moved to: {g or 'the local model’s choice'}")

    def on_key(self, _w, ev):
        if ev.keyval == Gdk.KEY_Delete:
            self.on_bin()
            return True
        if ev.keyval == Gdk.KEY_F2:
            self.on_rename()
            return True
        if ev.keyval == Gdk.KEY_space:
            self.on_read()
            return True
        if ev.state & Gdk.ModifierType.CONTROL_MASK and ev.keyval in (Gdk.KEY_d, Gdk.KEY_D):
            self.on_fav()
            return True
        if ev.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.on_open()
            return True
        return False

    def confirm(self, text, ok_label, destructive=False):
        d = Gtk.MessageDialog(transient_for=self, modal=True,
                              message_type=Gtk.MessageType.QUESTION,
                              buttons=Gtk.ButtonsType.NONE)
        d.set_markup(text)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        b = d.add_button(ok_label, Gtk.ResponseType.OK)
        b.get_style_context().add_class("destructive-action" if destructive else "suggested-action")
        d.set_default_response(Gtk.ResponseType.CANCEL)
        go = d.run() == Gtk.ResponseType.OK
        d.destroy()
        return go

    # ---- the Bin ---------------------------------------------------------------------

    def on_bin(self):
        ids = [i for i in self.selected_ids() if i in self.by_id]
        open_ = [i for i in ids if i in self.live]
        ids = [i for i in ids if i not in self.live]
        if open_:
            self.say(f"Skipping {len(open_)} open session(s): close them first.")
        if not ids:
            self.say("Nothing to bin. (Open sessions can't be binned: close them first.)")
            return
        listing = "\n".join(f"  • {_esc(self.by_id[i]['title'][:70])}" for i in ids[:12])
        if len(ids) > 12:
            listing += f"\n  …and {len(ids) - 12} more"
        if not self.confirm(f"Move {len(ids)} session{'s' if len(ids) != 1 else ''} to the "
                            f"Bin?\n\n{listing}\n\nYou can restore them for {BIN_DAYS} days. "
                            "After that they are deleted for good.", "Move to Bin", True):
            return
        self.move_files(ids, move_to_bin, "🗑")

    def show_bin(self):
        d = Gtk.Dialog(title="Bin", transient_for=self, modal=True, use_header_bar=True)
        d.set_default_size(960, 520)
        area = d.get_content_area()
        lbl = Gtk.Label(xalign=0, margin=12)
        lbl.set_markup(f"<small>Sessions here are deleted for good {BIN_DAYS} days after they "
                       "were binned (checked whenever this tool runs).</small>")
        lbl.get_style_context().add_class("sb-dim")
        area.pack_start(lbl, False, False, 0)
        # id, title, folder, binned, days left, size  +  numbers to sort by
        store = Gtk.ListStore(str, str, str, str, str, str, float, float, float)
        bsort = Gtk.TreeModelSort(model=store)
        bsort.set_sort_func(1, _text_sort(1), None)
        bsort.set_sort_func(2, _text_sort(2), None)
        bsort.set_sort_column_id(6, Gtk.SortType.DESCENDING)    # newest binned first
        view = Gtk.TreeView(model=bsort)
        view.set_rubber_banding(True)
        view.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)
        for i, (name, sort_i) in enumerate([("Session", 1), ("Folder", 2), ("Binned", 6),
                                            ("Days left", 7), ("Size", 8)]):
            cell = Gtk.CellRendererText(ypad=6, xpad=6)
            if i < 2:
                cell.set_property("ellipsize", Pango.EllipsizeMode.END)
            col = Gtk.TreeViewColumn(name, cell, text=i + 1)
            col.set_sort_column_id(sort_i)
            col.set_clickable(True)
            col.set_resizable(True)
            col.set_expand(i == 0)
            col.set_min_width(300 if i == 0 else 90)
            view.append_column(col)
        sw = Gtk.ScrolledWindow()
        sw.add(view)
        area.pack_start(sw, True, True, 0)

        def fill():
            store.clear()
            for it in bin_items():
                store.append([it["id"], it["title"], short_dir(it.get("cwd", "")),
                              time.strftime("%d %b %H:%M", time.localtime(it["deleted_at"])),
                              f"{it['days_left']:.0f}", size_h(it["size"]),
                              float(it["deleted_at"]), float(it["days_left"]),
                              float(it["size"])])
            d.get_header_bar().set_subtitle(f"{len(store)} session(s)")

        def picked():
            model, paths = view.get_selection().get_selected_rows()
            return [model[p][0] for p in paths]

        def in_turn(ids, fn, mark):
            """In the background: across drives, or with a huge session, it can take minutes."""
            names = {r[0]: r[1] for r in store}

            def work():
                for sid in ids:
                    try:
                        ok, msg = fn(sid)
                    except Exception as e:
                        ok, msg = False, str(e)
                    GLib.idle_add(self.say, f"  {mark if ok else '❌'} {names.get(sid, sid[:8])[:50]} — {msg}")

                def after():
                    if d.get_visible():
                        fill()
                    self.update_summary()
                    self.reload()
                    return False
                GLib.idle_add(after)
            threading.Thread(target=work, daemon=True).start()

        def do_restore(*_):
            in_turn(picked(), restore, "↩")

        def do_delete(ids):
            if not ids:
                return
            names = {r[0]: r[1] for r in store}
            listing = "\n".join(f"  • {_esc(names.get(i, i)[:70])}" for i in ids[:15])
            if len(ids) > 15:
                listing += f"\n  …and {len(ids) - 15} more"
            if not self.confirm(f"Delete {len(ids)} session{'s' if len(ids) != 1 else ''} "
                                f"<b>for good</b>?\n\n{listing}\n\nThis cannot be undone.",
                                "Delete for good", True):
                return
            in_turn(ids, delete_forever, "✖")

        hb = d.get_header_bar()
        b = self._btn("Restore", "edit-undo-symbolic", "Put the selected sessions back",
                      do_restore, "suggested-action")
        hb.pack_start(b)
        b = self._btn("Delete for good", None, "", lambda: do_delete(picked()),
                      "destructive-action")
        hb.pack_end(b)
        b = self._btn("Empty Bin", None, "", lambda: do_delete([r[0] for r in store]))
        hb.pack_end(b)
        fill()
        d.show_all()

    def paused_ids(self):
        """Sessions paused (with Pause all) and not open again."""
        p = load_state().get("paused") or {}
        return [i for i in p.get("ids", []) if i in self.by_id and i not in self.live]

    def on_reopen(self):
        if self.paused_ids():
            ids = self.paused_ids()
            update_state(lambda st: st.pop("paused", None))
            self.say(f"Reopening the {len(ids)} paused session{'s' if len(ids) != 1 else ''}")
            self.launch(ids)
            return
        ids, how = before_reboot(self.sessions)
        if not ids:
            self.say("No record of sessions open before the reboot.")
            return
        self.say(f"Reopening — {how}")
        self.launch(ids)

    # ---- pause & reboot ------------------------------------------------------------------

    PAUSE_MODES = [("pause", "Pause only", "The computer stays on. A bar at the top offers to reopen them "
                    "whenever you like."),
                   ("reopen", "Restart the computer, then reopen them", "They reopen by themselves after you "
                    "log in."),
                   ("reboot", "Restart the computer, and don't reopen them", "They stay closed; open any of "
                    "them later from the list.")]

    def build_pause_dialog(self, plan, mode="reopen"):
        d = Gtk.Dialog(title="Pause sessions", transient_for=self, modal=True,
                       use_header_bar=True)
        d.set_default_size(640, -1)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=18)
        d.get_content_area().add(box)
        head = Gtk.Label(xalign=0)
        head.set_line_wrap(True)
        head.set_markup(f"<big><b>Close {len(plan)} open session{'s' if len(plan) != 1 else ''} "
                        "cleanly?</b></big>")
        box.pack_start(head, False, False, 0)
        self.p_mode, group = {}, None
        for key, label, desc in self.PAUSE_MODES:
            rb = Gtk.RadioButton.new_from_widget(group)
            group = group or rb
            l = Gtk.Label(xalign=0)
            l.set_line_wrap(True)
            l.set_markup(f"<b>{label}</b>\n<small>{desc}</small>")
            rb.add(l)
            rb.set_active(key == mode)
            box.pack_start(rb, False, False, 0)
            self.p_mode[key] = rb

        lst = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        lst.get_style_context().add_class("frame")
        busy = []
        for p in plan:
            row = Gtk.Box(spacing=8, margin=8)
            row.pack_start(Gtk.Label(label=p["title"][:60], xalign=0), True, True, 0)
            if p["status"] in WORKING:
                busy.append(p)
                row.pack_end(self._pill("busy", "sb-warn"), False, False, 0)
            if p["scratch"] >= SCRATCH_WARN:
                row.pack_end(self._pill(f"{size_h(p['scratch'])} in /tmp", "sb-warn"),
                             False, False, 0)
            if p["remote"]:
                row.pack_end(self._pill("📱", "sb-phone"), False, False, 0)
            lst.add(row)
        many = Gtk.ScrolledWindow(propagate_natural_height=True, max_content_height=300)
        many.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)   # many open: it scrolls
        many.add(lst)
        box.pack_start(many, False, False, 0)

        notes = ["Each session is closed cleanly: Claude saves every message as it goes, so nothing "
                 "is lost, and each can carry on where it stopped.",
                 "After a restart, sessions on external drives reopen once the drive is mounted "
                 "(it waits up to 3 minutes)."]
        if any(p["scratch"] >= SCRATCH_WARN for p in plan):
            notes.append("<b>⚠ /tmp is wiped by every reboot.</b> The sessions marked "
                         "\"in /tmp\" have scratch files there: ask them to save anything "
                         "important first.")
        notes.append("If you restart: other programs close as in any restart, so save your work first.")
        if can_reboot() != "yes":
            notes.append("Someone else is logged in (maybe over SSH), so your desktop will "
                         "show its own restart dialog to confirm.")
        n = Gtk.Label(xalign=0)
        n.set_line_wrap(True)
        n.set_markup("<small>" + "\n\n".join(f"• {x}" for x in notes) + "</small>")
        box.pack_start(n, False, False, 0)

        self.p_wait = Gtk.CheckButton(label=f"Wait for the {len(busy)} busy session"
                                      f"{'s' if len(busy) != 1 else ''} to finish first")
        self.p_wait.set_active(True)
        if busy:
            box.pack_start(self.p_wait, False, False, 0)

        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        go = d.add_button("", Gtk.ResponseType.OK)

        def label(*_):
            pause = self.p_mode["pause"].get_active()
            go.set_label("Pause them" if pause else "Pause and restart")
            ctx = go.get_style_context()
            ctx.remove_class("suggested-action" if not pause else "destructive-action")
            ctx.add_class("suggested-action" if pause else "destructive-action")
        for rb in self.p_mode.values():
            rb.connect("toggled", label)
        label()
        return d, busy

    def on_pause_reboot(self, mode="reopen"):
        plan = pause_plan(self.sessions)
        if not plan:
            if mode == "pause":
                self.say("No Claude sessions are open: there is nothing to pause.")
            elif self.confirm("No Claude sessions are open. Restart the computer anyway?", "Restart", True):
                self.say(do_reboot())
            return
        d, busy = self.build_pause_dialog(plan, mode)
        d.show_all()
        ok = d.run() == Gtk.ResponseType.OK
        wait = self.p_wait.get_active() and bool(busy)
        mode = next(k for k, rb in self.p_mode.items() if rb.get_active())
        d.destroy()
        if not ok:
            return
        self.run_pause(plan, wait, mode)

    def run_pause(self, plan, wait, mode="reopen"):
        """Progress window: wait for busy ones, close each, then (unless only pausing) count down
        and restart. mode: "pause", "reopen" (after the restart) or "reboot" (don't reopen)."""
        prog = Gtk.Dialog(title="Pausing sessions", transient_for=self, modal=True,
                          use_header_bar=True)
        prog.set_default_size(560, 300)
        lbl = Gtk.Label(xalign=0, margin=18)
        lbl.set_line_wrap(True)
        prog.get_content_area().pack_start(lbl, True, True, 0)
        cancel = prog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        state = {"cancel": False, "closed": False}

        def answered(*_):
            if state.get("done"):                     # paused: just close this window
                prog.destroy()
                return
            state["cancel"] = True
            if state.get("waiting"):                  # the restart never came
                state["waiting"] = False
                disarm_reopen()
                prog.destroy()
                self.live = live_sessions()
                self.launch([i for i in self._paused if i in self.by_id])
        prog.connect("response", answered)
        prog.connect("delete-event", lambda *_: (answered(), True)[1])     # the X button = Cancel
        prog.show_all()

        if mode == "reopen":
            arm_reopen(plan)
        self.say(f"⏸ {len(plan)} session(s): " + {"pause": "pausing; the computer stays on",
                                                   "reopen": "pausing; they reopen after the restart",
                                                   "reboot": "closing for a restart; they won't reopen"}[mode])

        def ui(text):
            GLib.idle_add(lbl.set_markup, text)

        def work():
            if wait:
                while not state["cancel"]:
                    busy = [p for p in pause_plan(self.sessions) if p["status"] in WORKING]
                    if not busy:
                        break
                    ui("<b>Waiting for busy sessions to finish…</b>\n\n" +
                       "\n".join(f"  ◐ {_esc(p['title'][:60])}" for p in busy) +
                       "\n\n<small>Cancel stops here: nothing has been closed.</small>")
                    time.sleep(3)
            if state["cancel"]:
                disarm_reopen()
                GLib.idle_add(self.say, "Cancelled before anything was closed.")
                GLib.idle_add(prog.destroy)
                return
            lines = []
            closing = pause_plan(self.sessions)
            if mode == "reopen":
                arm_reopen(closing)              # the record matches what is closed
            else:
                expect_closed()                  # closed on purpose: not "lost"
            self._paused = [p["id"] for p in closing]
            for p in closing:
                if state["cancel"]:                   # stopped half-way: put back what was closed
                    if mode == "reopen":
                        disarm_reopen()
                    done = [x["id"] for x in closing[:closing.index(p)]]
                    GLib.idle_add(self.say, f"Stopped: reopening the {len(done)} session(s) already closed.")
                    GLib.idle_add(lambda: (setattr(self, "live", live_sessions()), self.launch(done),
                                           prog.destroy(), False)[3])
                    return
                now = live_sessions().get(p["id"])    # looked at again: it may have changed meanwhile
                if not now:
                    ok, msg = True, "already closed"
                else:
                    ok, msg = close_session(dict(p, pid=now["pid"], tmux=now.get("tmux", ""), status=now["status"]))
                lines.append(f"  {'✓' if ok else '•'} {_esc(p['title'][:50])} — {msg}")
                ui("<b>Closing sessions…</b>\n\n" + "\n".join(lines))
                GLib.idle_add(self.say, f"  ⏸ {p['title'][:60]} — {msg}")
            state["closed"] = True
            if mode == "pause":                  # nothing more: they wait to be reopened
                ids = list(self._paused)
                update_state(lambda st: st.__setitem__("paused", {"ids": ids, "when": time.time()}))
                ui("<b>All paused.</b> The computer stays on.\n\n" + "\n".join(lines)
                   + "\n\n<small>To carry on: the bar at the top of the window, or ☰ > Reopen what was "
                   "open before.</small>")
                state["done"] = True
                GLib.idle_add(cancel.set_label, "Close")
                GLib.idle_add(lambda: (setattr(self, "live", live_sessions()), self.update_summary(), False)[2])
                return
            if mode == "reboot":                 # nothing to offer after the restart either
                for f in (OPEN_SET, PREV_SET):
                    try:
                        os.remove(f)
                    except OSError:
                        pass
            for n in range(5, 0, -1):
                if state["cancel"]:
                    disarm_reopen()
                    GLib.idle_add(self.say, "Reboot cancelled: reopening the sessions "
                                            "that were paused.")
                    GLib.idle_add(prog.destroy)
                    GLib.idle_add(lambda: (setattr(self, "live", live_sessions()),
                                           self.launch(list(self._paused)), False)[2])
                    GLib.idle_add(self.reload)
                    return
                ui("<b>All paused.</b>\n\n" + "\n".join(lines) +
                   f"\n\n<big><b>Rebooting in {n}…</b></big>")
                time.sleep(1)
            msg = do_reboot()
            GLib.idle_add(self.say, msg)
            ui("<b>Restarting…</b> " + ("Your sessions reopen after you log in." if mode == "reopen"
                                          else "Your sessions stay closed.") + "\n\n" + _esc(msg)
               + "\n\n<small>Still here? The computer didn't restart. Close this window to reopen "
               "the sessions that were paused.</small>")
            state["waiting"] = True
            GLib.idle_add(cancel.set_label, "Close and reopen sessions")
        threading.Thread(target=work, daemon=True).start()


def set_app_identity():
    """Name and icon for every Musterpoint window, so the taskbar, Alt+Tab and the
    menu all show the Musterpoint icon (not a generic terminal)."""
    GLib.set_prgname("musterpoint")
    GLib.set_application_name("Musterpoint")
    if Gtk.IconTheme.get_default().has_icon("musterpoint"):
        Gtk.Window.set_default_icon_name("musterpoint")
    elif os.path.exists(ICON_FILE):
        Gtk.Window.set_default_icon_from_file(ICON_FILE)


def main(view=None):
    set_app_identity()
    w = Sessions(view)
    w.show_all()
    Gtk.main()
