"""The Appearance window: theme (with colour swatches), layout density and size.
Every change applies straight away and is remembered."""

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib            # noqa: E402

from .themes import THEMES, SYSTEM             # noqa: E402

DENSITIES = [
    ("compact", "Compact", "One line per session, tight spacing: the most on screen."),
    ("comfortable", "Comfortable", "Two lines per session (title and first words). The default."),
    ("spacious", "Detailed", "Three lines per session: adds what it is waiting on you for, or what is left."),
]


def _rgb(hexcol):
    h = hexcol.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


class AppearanceDialog(Gtk.Dialog):

    def __init__(self, parent):
        super().__init__(title="Appearance", transient_for=parent, modal=False,
                         use_header_bar=True)
        self.win = parent
        self.set_default_size(600, 760)
        area = self.get_content_area()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=16)
        area.pack_start(box, True, True, 0)

        def head(text, sub):
            l = Gtk.Label(xalign=0)
            l.set_markup(f"<b>{text}</b>\n<small>{sub}</small>")
            l.set_line_wrap(True)
            box.pack_start(l, False, False, 0)

        # Theme: a real scrolling list (no empty space past the end), with swatches
        head("Theme", "Click one to try it. Your desktop's own theme is the first choice.")
        self.themes = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        current = parent.ui.get("theme", SYSTEM)
        for name in [SYSTEM] + list(THEMES):
            r = Gtk.ListBoxRow()
            r.theme = name
            row = Gtk.Box(spacing=10, margin=6)
            sw = Gtk.DrawingArea()
            sw.set_size_request(110, 22)
            sw.connect("draw", self._draw_swatch, name)
            row.pack_start(sw, False, False, 0)
            row.pack_start(Gtk.Label(label=name, xalign=0), True, True, 0)
            kind = THEMES[name]["kind"] if name in THEMES else "desktop"
            k = Gtk.Label(label=kind)
            k.get_style_context().add_class("dim-label")
            row.pack_end(k, False, False, 0)
            r.add(row)
            self.themes.add(r)
            if name == current:
                self.themes.select_row(r)
        self.themes.connect("row-selected", self.on_theme)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(260)
        scroll.add(self.themes)
        frame = Gtk.Frame()
        frame.add(scroll)
        box.pack_start(frame, True, True, 0)

        # Density
        head("Layout density", "How much space goes between things.")
        group = None
        for key, label, desc in DENSITIES:
            rb = Gtk.RadioButton.new_from_widget(group)
            group = group or rb
            l = Gtk.Label(xalign=0)
            l.set_markup(f"<b>{label}</b>  <small>{desc}</small>")
            rb.add(l)
            rb.set_active(parent.density == key)
            rb.connect("toggled", self.on_density, key)
            box.pack_start(rb, False, False, 0)

        head("Layout", "Where the buttons and the menu go.")
        group = None
        for key, label, desc in parent.LAYOUTS:
            rb = Gtk.RadioButton.new_from_widget(group)
            group = group or rb
            l = Gtk.Label(xalign=0)
            l.set_line_wrap(True)
            l.set_markup(f"<b>{label}</b>  <small>{desc}</small>")
            rb.add(l)
            rb.set_active(parent.layout == key)
            rb.connect("toggled", lambda b, k=key: b.get_active() and self.win.set_layout(k))
            box.pack_start(rb, False, False, 0)

        # Families
        head("Families in the list", "A session continued in another (a part 2, or a copy) is one family. "
                                     "This works when the list is sorted by Last active.")
        group = None
        for key, label, desc in parent.FAM_MODES:
            rb = Gtk.RadioButton.new_from_widget(group)
            group = group or rb
            l = Gtk.Label(xalign=0)
            l.set_line_wrap(True)
            l.set_markup(f"<b>{label}</b>  <small>{desc}</small>")
            rb.add(l)
            rb.set_active(parent.fam_mode() == key)
            rb.connect("toggled", lambda b, k=key: b.get_active() and self.win.set_family_view(mode=k))
            box.pack_start(rb, False, False, 0)
        looks = Gtk.Box(spacing=12, margin_start=24)
        looks.pack_start(Gtk.Label(label="Earlier parts look:"), False, False, 0)
        group = None
        for key, label in parent.FAM_LOOKS:
            rb = Gtk.RadioButton.new_with_label_from_widget(group, label)
            group = group or rb
            rb.set_active(parent.ui.get("fam_look", "faded") == key)
            rb.connect("toggled", lambda b, k=key: b.get_active() and self.win.set_family_view(look=k))
            looks.pack_start(rb, False, False, 0)
        box.pack_start(looks, False, False, 0)

        # Size
        head("Size", "Makes text (and everything sized by it) smaller or bigger. "
                     "Shortcuts: Ctrl+= bigger, Ctrl+− smaller, Ctrl+0 reset.")
        srow = Gtk.Box(spacing=8)
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 70, 150, 10)
        self.scale.set_value(parent.scale_pct)
        self.scale.set_digits(0)
        self.scale.set_hexpand(True)
        for v in (70, 100, 150):
            self.scale.add_mark(v, Gtk.PositionType.BOTTOM, f"{v}%")
        self.scale.connect("format-value", lambda _s, v: f"{int(v)}%")
        self.scale.connect("value-changed", self.on_scale)
        srow.pack_start(self.scale, True, True, 0)
        reset = Gtk.Button(label="Reset")
        reset.connect("clicked", lambda *_: self.scale.set_value(100))
        srow.pack_start(reset, False, False, 0)
        box.pack_start(srow, False, False, 0)

    def _draw_swatch(self, area, cr, name):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        t = THEMES.get(name)
        if t:
            cols = [t["bg"], t["bg2"], t["accent"], t["green"], t["amber"], t["purple"]]
            cols = [_rgb(c) for c in cols]
        else:
            ctx = self.win.get_style_context()
            cols = []
            for n in ("theme_bg_color", "theme_base_color", "theme_selected_bg_color",
                      "theme_fg_color"):
                ok, c = ctx.lookup_color(n)
                cols.append((c.red, c.green, c.blue) if ok else (0.5, 0.5, 0.5))
        bw = w / len(cols)
        for i, c in enumerate(cols):
            cr.set_source_rgb(*c)
            cr.rectangle(i * bw, 0, bw + 0.5, h)
            cr.fill()
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.6)
        cr.rectangle(0.5, 0.5, w - 1, h - 1)
        cr.set_line_width(1)
        cr.stroke()

    def on_theme(self, _lb, row):
        if row is not None:
            self.win.set_theme(row.theme)

    def on_density(self, rb, key):
        if rb.get_active():
            self.win.set_density(key)

    def on_scale(self, s):
        self.win.set_scale(int(round(s.get_value() / 10) * 10))
