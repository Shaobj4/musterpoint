import os, sys, json, sqlite3, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import musterpoint.gui as g
from musterpoint import core, search
from gi.repository import Gtk

P = "Zq7!fakepass"
g.live_sessions = lambda *a, **k: {}


def dirty():
    s = core.all_sessions()[0]
    search.update(core.all_sessions())
    db = sqlite3.connect(search.DB)
    db.execute("INSERT INTO msgs(sid,role,ts,text) VALUES(?,'user','x',?)", (s["id"], f"yak password is {P}"))
    db.commit()
    db.close()
    p = core.summary_path(s["id"])
    d = json.load(open(p))
    d["summary"]["about"] = f"password is {P}"
    json.dump(d, open(p, "w"))
    open(core.STATE + "/index-v3.json", "w").write(P)


def left():
    return [
        f
        for r, _, fs in os.walk(core.STATE)
        for f in fs
        if b"fakepass" in open(os.path.join(r, f), "rb").read()
    ]


dirty()
core.scrub_old_copies()
dirty()
assert left(), "an old window wrote again after the helper's clean-up"
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)


def end():
    if "window" not in core.load_state().get("scrubbed", []):
        return True
    assert not left(), left()
    assert core.scrub_old_copies("window") == 0
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(1500, end)
GLib.timeout_add_seconds(40, lambda: (print(left()), os._exit(3)))
Gtk.main()
