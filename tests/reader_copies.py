"""Newer Claude Code also writes a copy of each request it sends ("api-request-blob"). The reader,
chat, search and the live line show only the real messages. You and Claude look different. The
details panel wraps when it is narrow instead of being cut off."""
import json, os, sys, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import switchboard.gui as g
from switchboard import core, search, activity
from switchboard.reader import build_html
from gi.repository import Gtk, Gdk

g.live_sessions = lambda *a, **k: {}
core.live_sessions = g.live_sessions
s = core.all_sessions()[0]
L = lambda **k: json.dumps(k) + "\n"
ts = "2026-12-04T08:00:00Z"
with open(s["path"], "a") as fh:
    fh.write(L(type="user", timestamp=ts, message={"role": "user", "content": "my own words, typed by me"}))
    fh.write(L(type="api-request-blob", hash="x", message={"role": "user", "content": [
        {"type": "text", "text": "<system-reminder>\nAttribution for git commits\n</system-reminder>\n"}]}))
    fh.write(L(type="api-request-blob", hash="y", message={"role": "user", "content": [
        {"type": "text", "text": "my own words, typed by me"}]}))
    fh.write(L(type="api-request-blob", hash="z", message={"role": "assistant", "content": [
        {"type": "text", "text": "the reply, once"}]}))
    fh.write(L(type="assistant", timestamp=ts, message={"id": "m1", "role": "assistant", "content": [
        {"type": "text", "text": "the reply, once"}]}))
s = [x for x in core.all_sessions() if x["id"] == s["id"]][0]
ent = core.transcript(s["path"])
mine = [e for e in ent if e["text"] == "my own words, typed by me"]
claude = [e for e in ent if e["text"] == "the reply, once"]
assert [e["role"] for e in mine] == ["user"] and len(claude) == 1, (mine, claude)
assert not any("system-reminder" in e["text"] or "Attribution" in e["text"] for e in ent)
page = build_html(s, ent)
assert page.count('class="msg claude"') == sum(e["role"] == "claude" for e in ent) and ".user .who" in page
search.update(core.all_sessions())
db = search.reader()
assert db.execute("select count(*) from msgs where text like '%Attribution%'").fetchone()[0] == 0
assert db.execute("select count(*) from msgs where text like '%the reply, once%'").fetchone()[0] == 1
assert activity.line(s, {"status": "busy", "since": 0}) is not None
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.resize(1300, 800)
w.show_all()


def shot(name, win=None):
    x = (win or w).get_window()
    Gdk.pixbuf_get_from_window(x, 0, 0, x.get_width(), x.get_height()).savev(H + "/" + name, "png", [], [])


def go():
    w.go_to(s["id"])
    GLib.timeout_add(1200, narrow)


def narrow():
    side = w.side
    w.hpane.set_position(w.hpane.get_allocated_width() - 120)     # try to squeeze it very thin
    GLib.timeout_add(1200, lambda: check(side))


def check(side):
    alloc = side.get_allocated_width()
    need = side.get_child().get_preferred_width()[0]
    assert alloc + 2 >= need, f"cut off: {alloc} wide but needs {need}"
    assert alloc < 420, f"wraps instead of staying wide: {alloc}"
    shot("narrow.png")
    from switchboard.reader import Reader
    r = Reader(w, s)
    r.set_accept_focus(False)
    r.show_all()
    GLib.timeout_add(2500, lambda: (shot("reader.png", r), print("ALL PASSED"), os._exit(0)))


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(40, lambda: os._exit(3))
Gtk.main()
