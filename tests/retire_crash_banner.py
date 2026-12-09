import os, sys, json, traceback, subprocess, time

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import musterpoint.gui as g
from musterpoint import retire, core

retire.TEMP = ("/tmp/sb-t18",)
from gi.repository import Gtk

live = {}
g.live_sessions = lambda *a, **k: dict(live)
core.live_sessions = g.live_sessions
mk = lambda: {
    "status": "idle",
    "remote": False,
    "tmux": "",
    "name": "n",
    "pid": 1,
    "kind": "interactive",
    "cwd": "",
    "waitingFor": "",
}
# --- retire: a real little git repo
R = H + "/repo"
os.makedirs(R)
G = lambda *a: subprocess.run(
    ["git", "-C", R, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True
)
G("init", "-q")
open(R + "/a.txt", "w").write("1")
G("add", ".")
G("commit", "-qm", "x")
open(R + "/a.txt", "w").write("2")
ss = core.all_sessions()
st = core.load_state()
s = next(x for x in ss if "test suite" in x["title"])
T = "/tmp/sb-t18-%d.txt" % os.getpid()
open(T, "w").write("x")


def wrote(f):
    open(s["path"], "a").write(
        json.dumps(
            {
                "type": "assistant",
                "timestamp": "2026-12-01T10:00:00Z",
                "message": {"content": [{"type": "tool_use", "name": "Write", "input": {"file_path": f}}]},
            }
        )
        + "\n"
    )


for f in (R + "/a.txt", H + "/vanished.txt", T):
    wrote(f)
before = subprocess.run(["git", "-C", R, "status", "--porcelain"], capture_output=True, text=True).stdout
idx = os.stat(R + "/.git/index").st_mtime_ns
r = retire.check(s, ss, {})
t = " | ".join(x for _, x in r["facts"])
print(r["verdict"], "\n ", "\n  ".join(m + " " + x[:110] for m, x in r["facts"]))
assert (
    r["verdict"] == "not yet"
    and "aren't committed" in t
    and "temporary" in t
    and "no longer there" in t
    and "no backup copy" in t
)
assert os.stat(R + "/.git/index").st_mtime_ns == idx, "git untouched"
os.unlink(T)
assert any("open right now" in x for _, x in retire.check(s, ss, {s["id"]: mk()})["facts"])
# --- crash banner
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
got = []
said = []
w.say = lambda t: said.append(t)
w.launch = lambda ids: got.append(list(ids))


def go():
    a, b, c = [x["id"] for x in w.sessions[:3]]
    live.update({a: mk(), b: mk(), c: mk()})
    w.tick()
    live.pop(a)
    w.tick()
    assert core.lost_sessions(live) == [], "one closing is normal"
    live[a] = mk()
    w.tick()
    live.clear()
    w.tick()
    assert set(core.lost_sessions({})) == {a, b, c}
    w.live = {}
    w.update_summary()
    print(w.banner_lbl.get_text()[:90])
    assert w.banner.get_visible()
    w.on_banner(None, 1)
    assert set(got[0]) == {a, b, c}
    live[a] = mk()
    assert a not in core.lost_sessions(live)
    w.on_banner(None, 2)
    assert core.lost_sessions(live) == []
    live.update({b: mk(), c: mk()})
    w.tick()
    core.expect_closed()
    live.clear()
    w.tick()
    assert core.lost_sessions({}) == [], "closing on purpose isn't a crash"
    sel = w.view.get_selection()
    sel.unselect_all()
    for x in w.sort:
        if x[g.C_ID] == s["id"]:
            sel.select_iter(x.iter)
    w.on_retire()
    GLib.timeout_add(1500, end)


def helper():
    from musterpoint import watch
    import inspect

    cls = [c for _, c in inspect.getmembers(watch, inspect.isclass) if hasattr(c, "step")][0]
    h = cls()
    watch.live_sessions = lambda *a, **k: dict(live)
    watch.notify = lambda *a, **k: None
    h.want_summary = lambda *a: None
    core.update_state(lambda st: st.__setitem__("lost", {}))
    x = [y["id"] for y in w.sessions[:2]]
    live.clear()
    live.update({i: mk() for i in x})
    h.step()
    live.clear()
    h.step()
    assert set(core.lost_sessions({})) == set(x), "helper sees it"


def end():
    if not hasattr(w, "t0"):
        w.t0 = time.time()
        helper()
    d = [x for x in Gtk.Window.list_toplevels() if x.get_title() == "Safe to retire?"]
    if not d and time.time() - w.t0 < 20:
        return True
    print(
        "selected:",
        len(w.selected_ids()),
        "| windows:",
        len(d),
        "| waited",
        round(time.time() - w.t0, 1),
        "s | app said:",
        said[-3:],
    )
    assert len(d) == 1
    d[0].destroy()
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(40, lambda: os._exit(3))
Gtk.main()
