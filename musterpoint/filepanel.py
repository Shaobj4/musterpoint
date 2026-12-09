"""The Files panel beside a chat: what the session made, a preview, and "Open with"."""

import html
import os
import threading

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, GLib, Gio, GdkPixbuf, Pango, WebKit2      # noqa: E402

from . import activity, core                                            # noqa: E402
from .reader import Reader, _md, _hex, tidy                                   # noqa: E402

TEXT = {".txt", ".py", ".js", ".ts", ".json", ".css", ".html", ".sh", ".toml", ".yml", ".yaml",
        ".csv", ".ini", ".c", ".h", ".cpp", ".rs", ".go", ".java", ".lua", ".gd", ".sql", ".xml",
        ".log", ".cfg", ".conf", ".tsv", ""}
PICTURES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}
# never handed to whatever would run them: "Open with" lets you choose an editor
RUNS = {".sh", ".py", ".desktop", ".run", ".appimage", ".exe", ".jar", ".bat", ".pl", ".rb", ".msi",
        ".bin", ".com", ".scr", ".ps1", ".js", ".vbs", ".lnk", ".cpl", ".cmd", ".reg", ".hta", ".wsf"}
BIG = 600_000


def choice(ui, path):
    """The app you chose for this kind of file, or the usual one (a Gio.AppInfo or None)."""
    ext = os.path.splitext(path)[1].lower()
    want = (ui.get("open_with") or {}).get(ext)
    if want:
        for a in Gio.AppInfo.get_all():
            if a.get_id() == want:
                return a
    if ext in RUNS or os.access(path, os.X_OK):
        return None
    kind, _sure = Gio.content_type_guess(path, None)
    if Gio.content_type_can_be_executable(kind) and not kind.startswith("text/"):
        return None                                   # a program: you choose what opens it
    return Gio.AppInfo.get_default_for_type(kind, False)


class FilePanel(Gtk.Box):

    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=8)
        self.win, self.s, self.path, self.gen = win, None, "", 0
        top = Gtk.Label(xalign=0)
        top.set_markup("<b>Files</b>  <small><span alpha='60%'>made, changed or sent by this "
                       "session</span></small>")
        top.set_line_wrap(True)
        self.pack_start(top, False, False, 0)
        self.list = Gtk.ListBox(activate_on_single_click=False)   # one click previews, two open
        self.filling = False
        self.list.connect("row-selected", lambda _l, r: r is not None and not self.filling
                          and self.show(r.path))
        self.list.connect("row-activated", lambda _l, r: self.open(r.path))
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_size_request(260, 170)
        sw.add(self.list)
        self.pack_start(sw, False, True, 0)
        bar = Gtk.Box(spacing=6)
        self.b_open = win._btn("Open", None, "In your usual app", lambda: self.open(self.path))
        self.b_with = win._btn("Open with…", None, "Choose an app and remember it for this kind of "
                               "file", self.open_with)
        self.b_dir = win._btn("Folder", "folder-symbolic", "Show the folder it is in", self.folder)
        for b in (self.b_open, self.b_with, self.b_dir):
            bar.pack_start(b, False, False, 0)
        self.pack_start(bar, False, False, 0)
        self.stack = Gtk.Stack()
        st = WebKit2.Settings()
        st.set_enable_javascript(False)
        st.set_auto_load_images(False)
        self.web = WebKit2.WebView(settings=st)
        self.web.connect("mouse-target-changed", Reader.show_target)
        self.web.connect("decide-policy", lambda w, d, k: Reader.on_policy(self, w, d, k))
        self.stack.add_named(self.web, "web")
        self.pic = Gtk.Image()
        ps = Gtk.ScrolledWindow()
        ps.add(self.pic)
        self.stack.add_named(ps, "pic")
        self.pack_start(self.stack, True, True, 0)
        self._buttons()

    def _buttons(self):
        there = bool(self.path) and os.path.isfile(self.path)
        for b in (self.b_open, self.b_with, self.b_dir):
            b.set_sensitive(there)

    def load(self, s):
        """List s's files (read off the main thread)."""
        new = not self.s or self.s["id"] != s["id"]
        self.s = s
        self.gen += 1
        gen = self.gen
        if new:
            self.path = ""
            self.page("")

        def work():
            try:
                found = activity.files(s)[:300]
                found = [(p, t, os.path.isfile(p)) for p, t in found]
            except Exception:
                found = []
            GLib.idle_add(lambda: (self.fill(gen, found), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def fill(self, gen, found):
        if gen != self.gen:
            return
        if [(r.path, r.there) for r in self.list.get_children()
                if hasattr(r, "path")] == [(p, o) for p, _t, o in found] and found:
            self.again()
            return
        keep, self.filling = self.path, True
        for r in self.list.get_children():
            r.destroy()
        for p, t, there in found:
            r = Gtk.ListBoxRow()
            r.path, r.there = p, there
            l = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE, margin=4)
            name = GLib.markup_escape_text(os.path.basename(p).encode("utf-8", "replace").decode())
            l.set_markup(f"{name if there else '<s>' + name + '</s>'}  <small><span alpha='55%'>"
                         f"{core.ago(t) if t else ''}</span></small>")
            l.set_tooltip_text(p if there else p + " (no longer there)")
            r.add(l)
            self.list.add(r)
            if p == keep:
                self.list.select_row(r)
        if not found:
            r = Gtk.ListBoxRow(selectable=False, activatable=False)
            l = Gtk.Label(xalign=0, margin=6, label="None recorded. Files made only by commands "
                          "can't be listed.")
            l.set_line_wrap(True)
            r.add(l)
            self.list.add(r)
        self.list.show_all()
        self._buttons()
        self.filling = False
        self.again()

    def _stamp(self, path):
        try:
            st = os.stat(path)
            return (path, st.st_mtime_ns, st.st_size)
        except OSError:
            return (path, 0, 0)

    def again(self):
        """Show the chosen file afresh if it has changed, and only then."""
        if self.path and self._stamp(self.path) != getattr(self, "shown", None):
            self.show(self.path)

    def page(self, body, css=""):
        ctx = self.win.get_style_context()
        okb, bg = ctx.lookup_color("theme_base_color")
        okf, fg = ctx.lookup_color("theme_text_color")
        t = getattr(self.win, "theme", None)
        bg, fg = (t["bg"], t["fg"]) if t else (_hex(bg) if okb else "#2b2b2f",
                                               _hex(fg) if okf else "#e8e8ea")
        self.web.load_html(f"<!doctype html><meta charset=utf-8><style>body{{background:{bg};color:{fg};"
                           "font:14px/1.5 sans-serif;padding:8px 12px;overflow-wrap:anywhere}pre{white-space:"
                           "pre-wrap;font-size:13px}table{border-collapse:collapse}td,th{border:1px solid "
                           f"#8886;padding:3px 7px}}a{{color:inherit}}{css}</style>{body}", "about:blank")
        self.stack.set_visible_child_name("web")

    def show(self, path):
        self.path, self.shown = path, self._stamp(path)
        self._buttons()
        ext = os.path.splitext(path)[1].lower()
        try:
            if not os.path.isfile(path):
                return self.page("<p>It is no longer there (moved, deleted, or a drive is unplugged).</p>")
            if ext in PICTURES:
                _kind, wide, high = GdkPixbuf.Pixbuf.get_file_info(path)
                if os.path.getsize(path) > 30_000_000 or wide * high > 60_000_000:
                    return self.page("<p>Too big to show here. Press Open.</p>")
                self.pic.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(path, 520, 520))
                self.stack.set_visible_child_name("pic")
                return None
            if ext not in TEXT and ext != ".md":
                return self.page("<p>No preview for this kind of file. Press Open.</p>")
            with open(path, "rb") as fh:
                raw = fh.read(BIG + 1)
            if b"\0" in raw[:4000]:
                return self.page("<p>No preview for this kind of file. Press Open.</p>")
            text = raw[:BIG].decode("utf-8", "replace")
            more = "<p><i>Only the first part is shown.</i></p>" if len(raw) > BIG else ""
            if ext == ".md":
                import re
                body = re.sub(r'(<a\b[^>]*?)href="(?!https?://|mailto:)[^"]*"', r'\1href="#"', _md().convert(tidy(text)))
            else:
                body = "<pre>" + html.escape(text) + "</pre>"
            return self.page(body + more)
        except (OSError, GLib.Error) as e:
            return self.page("<p>Couldn't show it: " + html.escape(str(e)[:200]) + "</p>")

    def _launch(self, app, path):
        try:
            app.launch([Gio.File.new_for_path(path)], None)
            self.win.say(f"  📄 opened {os.path.basename(path)} in {app.get_name()}")
        except GLib.Error as e:
            self.win.say(f"  ❌ couldn't open {os.path.basename(path)}: {e.message}")

    def open(self, path):
        if not path or not os.path.isfile(path):
            return
        app = choice(self.win.ui, path)
        if app is None:
            self.path = path
            self.open_with()
        else:
            self._launch(app, path)

    def open_with(self):
        if not self.path or not os.path.isfile(self.path):
            return
        d = Gtk.AppChooserDialog.new(self.win, Gtk.DialogFlags.MODAL, Gio.File.new_for_path(self.path))
        d.set_heading(f"Open {os.path.splitext(self.path)[1] or 'this kind of'} files with")
        ok = d.run() == Gtk.ResponseType.OK
        app = d.get_app_info()
        d.destroy()
        if ok and app:
            self.remember(app)
            self._launch(app, self.path)

    def remember(self, app):
        ext = os.path.splitext(self.path)[1].lower()
        self.win.ui["open_with"] = dict(self.win.ui.get("open_with") or {}, **{ext: app.get_id()})
        self.win.save_ui()

    def folder(self):
        app = Gio.AppInfo.get_default_for_type("inode/directory", False)
        if app and self.path:
            self._launch(app, os.path.dirname(self.path))
