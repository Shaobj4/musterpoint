import os, sys, json, time, errno, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import musterpoint.gui as g
from musterpoint import core, agents as a
core.OPENING = 0  # these tests open the same session many times
from gi.repository import Gtk

g.live_sessions = lambda *x, **k: {}
core.live_sessions = g.live_sessions
s = core.all_sessions()[0]
side = s["path"][:-6]
os.makedirs(side, exist_ok=True)
open(side + "/x", "w").write("x")
N = H + "/newplace"
os.makedirs(N)
P = core._place
n = [0]


def second_fails(a1, b, c):
    n[0] += 1
    if n[0] == 2:
        raise OSError(errno.ENOSPC, "No space left on device")
    return P(a1, b, c)


core._place = second_fails
ok, m = core.rehome(s, N, {})
assert not ok and "put back" in m and os.path.exists(s["path"]) and os.path.exists(side + "/x"), m
core._place = P
assert (
    core.load_homes().get(s["id"]) != N
    and [x for x in core.all_sessions() if x["id"] == s["id"]][0]["cwd"] == s["cwd"]
)
W = core.atomic_write
core.atomic_write = lambda p, *k, **q: (
    (_ for _ in ()).throw(OSError(errno.ENOSPC, "full")) if p == core.HOMES else W(p, *k, **q)
)
ok, m = core.rehome(s, N, {})
assert not ok and os.path.exists(s["path"]) and os.path.exists(side + "/x"), m
core.atomic_write = W
ok, m = core.rehome(s, N, {})
assert ok and [x for x in core.all_sessions() if x["id"] == s["id"]][0]["cwd"] == N
C = H + "/.codex/sessions"
os.makedirs(C)
i = "01234567-89ab-cdef-0123-456789abcdef"
F = C + "/r.jsonl"
L = (
    lambda t: json.dumps(
        {
            "type": "response_item",
            "timestamp": "2026-12-03T10:00:00Z",
            "payload": {"type": "message", "role": "user", "content": [{"text": t}]},
        }
    )
    + "\n"
)
a.EVERY = 0
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)


def go():
    open(F, "w").write(
        json.dumps({"type": "session_meta", "payload": {"id": i, "cwd": H, "source": "cli"}})
        + "\n"
        + L("first words")
    )
    w.refresh_grown()
    GLib.timeout_add(2500, two)


def two():
    q = [x for x in w.sessions if x.get("agent")]
    assert len(q) == 1, "new chat appears by itself"
    w.old = q[0]["size"]
    open(F, "a").write(L("more words"))
    w.refresh_grown()
    GLib.timeout_add(2500, end)


def end():
    q = [x for x in w.sessions if x.get("agent")][0]
    assert q["size"] > w.old and "more words" in open(q["path"]).read()
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(30, lambda: os._exit(3))
Gtk.main()
