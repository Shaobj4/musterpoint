import os, sys, json, time, traceback, subprocess

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import switchboard.gui as g
from switchboard import phone as p
from gi.repository import Gtk

assert p.FILE.startswith(H) and p.AUTOSTART.startswith(H)
g.live_sessions = lambda *a, **k: {}
runs = []
p.launch = lambda: runs.append(1)
p.private_address = lambda: "100.64.0.9"
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)


def go():
    w.show_phone()
    d = w._phone
    d.set_accept_focus(False)
    assert "is off" in d.note.get_text()
    d.sw.set_active(True)
    assert not d.sw.get_state() and not runs and not p.settings().get("on"), "no passcode, no page"
    d.sw.set_active(False)
    d.one.set_text("abcdefgh1")
    d.two.set_text("different1")
    d.on_save(None)
    assert "different" in d.note.get_text() and not p.settings().get("hash")
    d.one.set_text("abcdefgh1")
    d.two.set_text("abcdefgh1")
    d.on_save(None)
    assert "saved" in d.note.get_text() and not d.one.get_text() and "abcdefgh1" not in open(p.FILE).read()
    d.sw.set_active(True)
    assert runs and p.settings()["on"] and "--phone-page" in open(p.AUTOSTART).read()
    GLib.timeout_add(800, end)


def end():
    d = w._phone
    assert "http://100.64.0.9:8788/" in d.note.get_text()
    d.sw.set_active(False)
    assert not p.settings()["on"] and not os.path.exists(p.AUTOSTART)
    d.destroy()
    r = subprocess.run(
        [sys.executable, "-B", os.environ["SB_CODE"] + "/bin/switchboard", "--phone-page"],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert "off" in r.stdout, (r.stdout, r.stderr[-200:])
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(40, lambda: os._exit(3))
Gtk.main()
