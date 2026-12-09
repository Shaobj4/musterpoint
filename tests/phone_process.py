import os, sys, json, time, threading, subprocess, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import musterpoint.gui as g
from musterpoint import phone as p, core, handover as h, search
from gi.repository import Gtk

g.live_sessions = lambda *a, **k: {}
core.live_sessions = g.live_sessions
assert p.FILE.startswith(H)
# 1 the real page process: starts, then stops on request
fake = H + "/fakebin"
os.makedirs(fake, exist_ok=True)
open(fake + "/tailscale", "w").write("#!/bin/sh\nexit 1\n")
os.chmod(fake + "/tailscale", 0o755)
p.set_passcode("long enough")
p.switch(True)
env = dict(os.environ, PATH=fake + ":" + os.environ["PATH"])
B = ["python3", "-B", os.environ["SB_CODE"] + "/bin/musterpoint"]
x = subprocess.Popen(B + ["--phone-page"], env=env, stdout=subprocess.DEVNULL)
time.sleep(4)
assert x.poll() is None
assert "already" in subprocess.run(B + ["--phone-page"], env=env, capture_output=True, text=True).stdout
p.start_at_login(True)
o = subprocess.run(B + ["--stop-phone-page", "--off"], env=env, capture_output=True, text=True).stdout
assert "stopped" in o, o
x.wait(8)
assert not p.settings()["on"] and not os.path.exists(p.AUTOSTART)
assert (
    "isn't running"
    in subprocess.run(B + ["--stop-phone-page"], env=env, capture_output=True, text=True).stdout
)
# 2 two messages at the same moment
log = []
h.SETTLE = 0.2


def slow(lv, pane, t):
    log.append(("start", t))
    time.sleep(0.5)
    log.append(("end", t))
    return True, "asked"


h._type = slow
res = []
T = [
    threading.Thread(
        target=lambda i=i: res.append(h.type_into({"status": "idle", "tmux": "t.%5", "pid": 7}, f"m{i}"))
    )
    for i in range(4)
]
[t.start() for t in T]
[t.join() for t in T]
assert (
    len(log) == 2 and sum(r[0] for r in res) == 1 and all("another message" in r[1] for r in res if not r[0])
), (log, res)
assert h.type_into({"status": "idle", "tmux": "t.%6", "pid": 7}, "other")[0]
seen = []
h._type = lambda lv, pane, t: (seen.append(lv["status"]), (True, ""))[1]
core.live_sessions = lambda *a, **k: {"z": {"pid": 7, "status": "busy"}}
h.type_into({"status": "idle", "tmux": "t.%5", "pid": 7}, "x")
assert seen == ["busy"], "uses the newest status"
core.live_sessions = g.live_sessions
# 4 fork shares a reply; binning one keeps the count; restoring doesn't double it
ss = core.all_sessions()
a, b = ss[0], ss[1]
line = (
    json.dumps(
        {
            "type": "assistant",
            "timestamp": "2026-12-03T10:00:00Z",
            "message": {
                "id": "shared1",
                "content": [{"type": "text", "text": "walrus"}],
                "usage": {"input_tokens": 5, "output_tokens": 777},
            },
        }
    )
    + "\n"
)
for s in (a, b):
    open(s["path"], "a").write(line)
ss = core.all_sessions()
search.update(ss)
tot = lambda: sum(r[2] for r in search.usage_by_day(400))
t0 = tot()
assert t0 >= 777
search.update([s for s in ss if s["id"] != a["id"]])
assert tot() == t0 and a["id"] not in search.search("walrus") and b["id"] in search.search("walrus")
search.update(ss)
assert tot() == t0 and a["id"] in search.search("walrus")
# 3 growing session
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)


def go():
    s = w.sessions[0]
    w.S, w.old = s, s["size"]
    open(s["path"], "a").write(json.dumps({"type": "ai-title", "aiTitle": "Brand new title"}) + "\n")
    sel = w.view.get_selection()
    sel.unselect_all()
    for r in w.sort:
        if r[g.C_ID] == s["id"]:
            sel.select_iter(r.iter)
    w._ticks = 11
    w._tick()
    GLib.timeout_add(1500, end)


def end():
    r = [r for r in w.store if r[g.C_ID] == w.S["id"]][0]
    assert w.S["size"] > w.old and r[g.C_BYTES] == w.S["size"] and r[g.C_TITLE] == w.S["title"], (
        w.S["title"],
        r[g.C_TITLE],
    )
    assert w.selected_ids() == [w.S["id"]], "selection kept"
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(40, lambda: os._exit(3))
Gtk.main()
