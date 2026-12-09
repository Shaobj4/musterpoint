import os, sys, json, time, traceback, threading, subprocess, shutil

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import musterpoint.gui as g
from musterpoint import todo, core, handover as h
from gi.repository import Gtk

live = {}
g.live_sessions = lambda *a, **k: dict(live)
core.live_sessions = g.live_sessions
# 1 many writers at once: nothing lost
open(g.TODO_FILE, "w").write("# T\n## A\n" + "".join(f"- [ ] Do: a{i}\n" for i in range(15)))


def ans():
    for i in range(15):
        while True:
            try:
                todo.answer(
                    g.TODO_FILE, [x for x in todo.load(g.TODO_FILE) if x["text"] == f"Do: a{i}"][0], "ok"
                )
                break
            except todo.Changed:
                time.sleep(0.01)


ts = [threading.Thread(target=ans)] + [
    threading.Thread(target=lambda k=k: [core.add_to_todo(f"S{k}", f"new {k}-{n}") for n in range(8)])
    for k in range(3)
]
[t.start() for t in ts]
[t.join() for t in ts]
t = open(g.TODO_FILE).read()
assert t.count("answered") == 15 and t.count("- [ ] new") == 24, (t.count("answered"), t.count("- [ ] new"))
assert core.add_to_todo("S0", "new 0-0").startswith("already")
open(g.TODO_FILE, "wb").write(b"# T\r\n\r\n## A\r\n- [ ] x\r\n")
core.add_to_todo("Z", "y")
b = open(g.TODO_FILE, "rb").read()
assert b.count(b"\n") == b.count(b"\r\n") and b"- [ ] y" in b
# 5 tmux failure reported
rr = subprocess.run
subprocess.run = lambda a, *k, **w: (
    subprocess.CompletedProcess(a, 1, "", "no server") if a[0] == "tmux" else rr(a, *k, **w)
)
ok, msg = core._launch("true", "t", H, "x", use_tmux=True)
assert not ok and "no server" in msg
subprocess.run = rr
# 4 archived transcript moved
s = dict(core.all_sessions()[0])
s["path"] = "/gone/" + s["id"] + ".jsonl"
F = H + "/ho.md"
h.QUIET = 0
open(F, "w").write("\n".join("# " + q + "\nok" for q in h.SECTIONS) + "\n" + h.END)
got = []
assert (
    h.go_on(s, F, start_session=lambda o: (got.append(o), (True, ""))[1])[0]
    and "/gone/" not in got[0]["message"]
)
assert not h.go_on(dict(s, id="none"), F, start_session=lambda o: (True, ""))[0]
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)


def find(x, t, o):
    if isinstance(x, t):
        o.append(x)
    if isinstance(x, Gtk.Container):
        for k in x.get_children():
            find(k, t, o)
    return o


texts = lambda: " | ".join(l.get_text() for l in find(w.needs_box, Gtk.Label, []))


def go():
    r = []
    w.reload = lambda: r.append(1)
    live["11111111-2222-3333-4444-555555555555"] = {
        "status": "idle",
        "remote": False,
        "tmux": "",
        "name": "n",
        "pid": 1,
        "kind": "interactive",
        "cwd": "",
        "waitingFor": "",
    }
    w.tick()
    w.tick()
    assert len(r) == 1, "list read again, not over and over"
    live.clear()
    w.view_key = "needs"
    w.render_needs()
    w.tick()
    x = w.sessions[0]
    p = core.summary_path(x["id"])
    d = json.load(open(p))
    d["summary"]["waiting_on_you"] = ["Brand new question?"]
    time.sleep(0.05)
    json.dump(d, open(p, "w"))
    e = [k for k in find(w.needs_box, Gtk.Entry, [])][0]
    e.set_text("typing")
    w.tick()
    assert "Brand new" not in texts(), "waits while typing"
    e.set_text("")
    w.tick()
    assert "Brand new question" in texts()
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(30, lambda: os._exit(3))
Gtk.main()
