"""The reader: one conversation shown as a chat, without opening the session.

Safety: conversations can contain text from web pages Claude fetched, so the
page runs with page scripts off, no images loaded, raw HTML shown as text, and
links opening in your normal browser instead of inside the reader.
"""

import html
import re
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, Gdk, GLib, WebKit2      # noqa: E402
import markdown                                        # noqa: E402

from .core import transcript, export_markdown, short_dir, ago, size_h, HOME   # noqa: E402

MAX_ENTRIES = 1600          # very long sessions: the start and the most recent part


def _md():
    md = markdown.Markdown(extensions=["fenced_code", "tables", "sane_lists"])
    # Show any HTML in the text as text, and never fetch images.
    for name in ("html_block",):
        try:
            md.preprocessors.deregister(name)
        except (KeyError, ValueError):
            pass
    for name in ("html", "image_link", "image_reference", "short_image_ref"):
        try:
            md.inlinePatterns.deregister(name)
        except (KeyError, ValueError):
            pass
    return md


ITEM = re.compile(r"^( *)([-*+]|\d{1,3}[.)]) ")
FENCE = re.compile(r"^( {0,3}| +)(`{3,}|~{3,})")


def _kind(line):
    s = line.lstrip(" ")
    m = ITEM.match(s)
    if m:
        return "ul" if m.group(2) in "-*+" else "ol"
    if re.match(r"#{1,6} ", s):
        return "h"
    return {">": "q", "|": "t"}.get(s[:1], "p")


def tidy(text):
    """Markdown as Claude writes it, made safe for python-markdown: a blank line wherever one
    kind of block follows another (a list straight after a sentence, a heading, a table); lists
    nested by 2 or 3 spaces put 4 spaces to each level; code fenced inside a list kept in it as
    indented code. What is inside a code block is never changed."""
    out, ctx, prev = [], None, ""
    fence = None                  # (mark, how many spaces to take off, what to put in front) or None
    ladder = []                   # how far each open nested list level is indented, as written
    for line in text.split("\n"):
        if fence:
            mark, cut, pad = fence
            f = FENCE.match(line)
            if f and f.group(2)[0] == mark[0] and len(f.group(2)) >= len(mark) and not line.strip(" `~"):
                fence, ctx = None, ("code" if pad is None else ctx)
                if pad is None:
                    out.append(line)
                else:
                    out.append("")
                prev = line
                continue
            if pad is None:
                out.append(line)
            else:
                body = line[min(cut, len(line) - len(line.lstrip(" "))):]
                out.append(pad + body if body.strip() else pad)   # a blank line stays in the code
            prev = line
            continue
        if not line.strip():
            out.append(line)
            prev = line
            continue
        lead = len(line) - len(line.lstrip(" "))
        f = FENCE.match(line)
        if lead >= 2 and ctx in ("ul", "ol"):
            while ladder and ladder[-1] >= lead + (0 if ITEM.match(line) else 1):
                ladder.pop()
            if ITEM.match(line):
                ladder.append(lead)
                line = " " * (4 * len(ladder)) + line[lead:]
            else:                                     # text or code that belongs to a list item
                depth = len(ladder) + 1
                if f:
                    fence = (f.group(2), lead, " " * (4 * depth + 4))
                    if out and out[-1].strip():
                        out.append("")
                    prev = line
                    continue
                if lead >= 4 * depth + 4:                 # already code at this level
                    pass
                elif lead - (ladder[-1] if ladder else 0) >= 6:   # code, written 2 spaces a level
                    line = " " * (4 * depth + 4 + lead - (ladder[-1] if ladder else 0) - 6) + line.lstrip(" ")
                else:
                    line = " " * (4 * depth) + line[lead:]
            out.append(line)
            prev = line
            continue
        if lead >= 4 and not f:                       # an indented code block
            out.append(line)
            prev = line
            continue
        k = "code" if f else _kind(line)
        if k in ("ul", "ol"):
            ladder = []
        if prev.strip() and (k != ctx or k == "h"):
            out.append("")
        if f:
            fence = (f.group(2), 0, None)
        ctx = k
        out.append(line)
        prev = line
    return "\n".join(out)


def _hex(rgba):
    return "#%02x%02x%02x" % (int(rgba.red * 255), int(rgba.green * 255), int(rgba.blue * 255))


def _rgba(hexcol, a):
    h = hexcol.lstrip("#")
    return "rgba(%d,%d,%d,%s)" % (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def render(entries, who_name="Claude"):
    """Entries as safe HTML (raw HTML shown as text, only web and mail links)."""
    md = _md()
    parts, run = [], None
    shown = entries
    cut = 0
    if len(entries) > MAX_ENTRIES:
        cut = len(entries) - MAX_ENTRIES
        shown = entries[:100] + [None] + entries[-(MAX_ENTRIES - 100):]
    for e in shown:
        if e is None:
            run = None
            parts.append(f'<div class="cut">… {cut} steps in the middle are left out here. '
                         'Export to Markdown to read everything.</div>')
            continue
        when = html.escape(e.get("ts", "")[11:16])
        if e["role"] == "result":
            continue                                 # the chat view adds it to its step
        if e["role"] == "tool":
            res = (f'<div class="res-h">result</div><pre>{html.escape(e["result"])}</pre>'
                   if e.get("result") else "")
            one = (f'<details class="tool" data-id="{html.escape(e.get("id", ""))}"><summary>🔧 {html.escape(e["text"])}</summary>'
                   f'<pre>{html.escape(e.get("input", ""))}</pre>{res}</details>')
            if run:                                  # steps in a row share one fold
                run.append(one)
            else:
                run = [one]
                parts.append(run)
            continue
        run = None
        first = html.escape(" ".join(e["text"].split())[:110])
        if e["role"] == "user":
            who, cls = "You", "user"
            body = html.escape(e["text"]).replace("\n", "<br>")
        else:
            who_, cls = who_name, "claude"
            who = html.escape(who_)
            md.reset()
            body = md.convert(tidy(e["text"]))
        parts.append(f'<details class="msg {cls}" open><summary class="who">{who} <span>{when}</span>'
                     f'<i class="peek">{first}</i></summary><div class="body">{body}</div></details>')
    parts = [p if isinstance(p, str) else
             f'<details class="steps"><summary>🔧 <b>{len(p)}</b> step{"s" if len(p) != 1 else ""}'
             f'</summary>{"".join(p)}</details>' for p in parts]
    # Only web and mail links survive (no javascript:, file:, data: ...).
    return [re.sub(r'(<a\b[^>]*?)href="(?!https?://|mailto:)[^"]*"', r'\1href="#"', p) for p in parts]


def build_html(s, entries, bg="#2b2b2f", fg="#e8e8ea", accent="#a371f7", body="", earlier=False):
    from .agents import NAMES, agent_of
    parts = render(entries, NAMES[agent_of(s)])
    title = html.escape(s["title"])
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
:root {{ color-scheme: dark light; }}
body {{ background:{bg}; color:{fg}; font: 15px/1.55 "Ubuntu", "Noto Sans", sans-serif;
        max-width: 980px; margin: 0 auto; padding: 18px 26px 80px; }}
h1.t {{ font-size: 22px; margin: 4px 0 2px; }}
.meta {{ opacity:.6; font-size: 13px; margin-bottom: 18px; }}
.msg {{ border-radius: 12px; padding: 10px 14px; margin: 12px 0; }}
/* yours: the theme's own accent, only a shade, so it belongs to the theme */
.user {{ background: {_rgba(accent, .10)}; border: 1px solid {_rgba(accent, .22)};
         border-left: 3px solid {_rgba(accent, .75)}; margin-left: 10%; }}
.user .who {{ color: {accent}; opacity: .95; }}
.claude {{ background: rgba(127,127,127,.06); border-left: 3px solid rgba(127,127,127,.25);
           margin-right: 6%; }}
.who {{ font-weight: 700; font-size: 12px; opacity: .75; margin-bottom: 4px; letter-spacing: .03em; }}
.who span {{ font-weight: 400; opacity: .7; margin-left: 6px; }}
.body p {{ margin: .45em 0; }}
pre, code {{ font-family: "Ubuntu Mono", monospace; font-size: 13px; }}
pre {{ background: rgba(0,0,0,.28); padding: 8px 10px; border-radius: 8px; overflow-x: auto;
       white-space: pre-wrap; word-break: break-word; }}
code {{ background: rgba(127,127,127,.18); padding: 1px 4px; border-radius: 4px; }}
pre code {{ background: none; padding: 0; }}
table {{ border-collapse: collapse; margin: 8px 0; font-size: 14px; }}
td, th {{ border: 1px solid rgba(127,127,127,.35); padding: 4px 8px; }}
summary.who {{ cursor: pointer; list-style: none; }}
summary.who::-webkit-details-marker {{ display: none; }}
.peek {{ display: none; font-weight: 400; opacity: .75; margin-left: 10px; font-style: normal; }}
details.msg:not([open]) .peek {{ display: inline; }}
details.msg:not([open]) {{ padding: 6px 14px; margin: 5px 0; }}
details.msg:not([open]) .who {{ margin: 0; }}
details.steps {{ margin: 4px 0 4px 10px; font-size: 13px; opacity: .8; }}
details.steps > summary {{ cursor: pointer; }}
body.nosteps details.steps {{ display: none; }}
details.tool {{ margin: 4px 0 4px 14px; font-size: 13px; opacity: .75; }}
details.tool summary {{ cursor: pointer; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
details.tool[open] {{ opacity: 1; }}
.res-h {{ font-size: 11px; opacity: .6; margin-top: 4px; }}
.cut {{ text-align:center; opacity:.6; margin: 24px 0; font-style: italic; }}
a {{ color: {accent}; }}
</style></head><body class="{body}">
<h1 class="t">{title}</h1>
<div class="meta">{html.escape(short_dir(s.get('cwd','')))} · last active {html.escape(ago(s['mtime']))} ·
{len(entries)} steps · {html.escape(size_h(s['size']))}</div>
{'<div class="cut">Only the newest part is shown here. Press Read to see all of it.</div>' if earlier else ''}
<div id="log">{''.join(parts)}</div>
</body></html>"""


class Reader(Gtk.Window):

    def __init__(self, parent, s, on_open=None, say=None, find=""):
        super().__init__(title=f"Read — {s['title']}")
        self.set_transient_for(None)
        self.set_default_size(1000, 900)
        self.s, self.say = s, (say or (lambda t: None))

        hb = Gtk.HeaderBar(show_close_button=True, title=s["title"][:70],
                           subtitle=f"{short_dir(s.get('cwd', ''))} · {ago(s['mtime'])}")
        self.set_titlebar(hb)
        if on_open:
            b = Gtk.Button(label="Open session")
            b.get_style_context().add_class("suggested-action")
            b.connect("clicked", lambda *_: on_open())
            hb.pack_start(b)
        b = Gtk.Button(label="Export…")
        b.set_tooltip_text("Save this conversation as a Markdown file")
        b.connect("clicked", lambda *_: self.export())
        hb.pack_start(b)
        self.find = Gtk.SearchEntry(placeholder_text="Find in conversation…")
        self.find.connect("search-changed", self.on_find)
        self.find.connect("activate", lambda *_: self.fc.search_next())
        hb.pack_end(self.find)

        st = WebKit2.Settings()
        st.set_enable_javascript(False)             # no scripts at all
        st.set_enable_javascript_markup(False)
        for name in ("set_enable_webgl", "set_enable_media", "set_enable_hyperlink_auditing",
                     "set_enable_dns_prefetching", "set_enable_webaudio"):
            if hasattr(st, name):
                getattr(st, name)(False)
        st.set_auto_load_images(False)
        st.set_enable_plugins(False) if hasattr(st, "set_enable_plugins") else None
        st.set_enable_html5_database(False)
        st.set_enable_html5_local_storage(False)
        self.web = WebKit2.WebView(settings=st)
        self.web.connect("mouse-target-changed", Reader.show_target)
        self.web.connect("decide-policy", self.on_policy)
        self.fc = self.web.get_find_controller()
        self._find_first = find
        self.web.connect("load-changed", self.on_loaded)
        self.add(self.web)
        self.connect("key-press-event", self.on_key)

        ctx = parent.get_style_context() if parent else self.get_style_context()
        okb, bg = ctx.lookup_color("theme_base_color")
        okf, fg = ctx.lookup_color("theme_text_color")
        self.bg, self.fg = (_hex(bg) if okb else "#2b2b2f"), (_hex(fg) if okf else "#e8e8ea")
        self.accent = "#a371f7"
        t = getattr(parent, "theme", None)
        if t:
            self.bg, self.fg, self.accent = t["bg"], t["fg"], t["accent"]
        self.web.load_html("<body style='background:%s;color:%s;font-family:sans-serif;"
                           "padding:30px'>Reading…</body>" % (self.bg, self.fg), "about:blank")

        def work():
            try:
                ent = transcript(s["path"])
                page = build_html(s, ent, self.bg, self.fg, self.accent)
            except Exception as e:
                page = f"<body>Couldn't read this session: {html.escape(str(e))}</body>"
            GLib.idle_add(self.web.load_html, page, "about:blank")
        import threading
        threading.Thread(target=work, daemon=True).start()

    def on_loaded(self, web, ev):
        """Once the conversation is shown, highlight the words you searched for."""
        if ev == WebKit2.LoadEvent.FINISHED and self._find_first and \
                "Reading…" not in (web.get_title() or "") and self._loaded_once:
            self.find.set_text(self._find_first)
            self._find_first = ""
        if ev == WebKit2.LoadEvent.FINISHED:
            self._loaded_once = True

    _loaded_once = False

    @staticmethod
    def show_target(web, hit, _mods):
        """Where a link really goes, whatever its words say."""
        web.set_tooltip_text(hit.get_link_uri() if hit.context_is_link() else None)

    def on_policy(self, web, decision, kind):
        """Never navigate inside the reader. Clicked links open in your browser."""
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            act = decision.get_navigation_action()
            uri = act.get_request().get_uri()
            if uri == "about:blank":
                return False
            decision.ignore()
            if act.get_navigation_type() == WebKit2.NavigationType.LINK_CLICKED and \
                    uri.startswith(("http://", "https://")):
                Gtk.show_uri_on_window(getattr(self, "win", self), uri, Gdk.CURRENT_TIME)
            return True
        if kind == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
            decision.ignore()
            return True
        return False

    def on_find(self, entry):
        t = entry.get_text()
        if t:
            self.fc.search(t, WebKit2.FindOptions.CASE_INSENSITIVE |
                           WebKit2.FindOptions.WRAP_AROUND, 10000)
        else:
            self.fc.search_finish()

    def on_key(self, _w, ev):
        ctrl = ev.state & Gdk.ModifierType.CONTROL_MASK
        if ctrl and ev.keyval in (Gdk.KEY_f, Gdk.KEY_F):
            self.find.grab_focus()
            return True
        if ev.keyval == Gdk.KEY_Escape:
            self.destroy()
            return True
        if ev.keyval == Gdk.KEY_F11:
            self.fullscreen() if not getattr(self, "_fs", False) else self.unfullscreen()
            self._fs = not getattr(self, "_fs", False)
            return True
        return False

    def export(self):
        d = Gtk.FileChooserDialog(title="Export conversation", transient_for=self,
                                  action=Gtk.FileChooserAction.SAVE)
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        d.add_button("Save", Gtk.ResponseType.OK)
        d.set_do_overwrite_confirmation(True)
        safe = "".join(c if c.isalnum() or c in " -_" else "-" for c in self.s["title"])[:60].strip()
        d.set_current_folder(HOME + "/Documents" if GLib.file_test(HOME + "/Documents",
                                                                    GLib.FileTest.IS_DIR) else HOME)
        d.set_current_name(f"{safe or 'session'}.md")
        path = d.get_filename() if d.run() == Gtk.ResponseType.OK else None
        d.destroy()
        if path:
            export_markdown(self.s, path)
            self.say(f"  📄 exported to {path}")
