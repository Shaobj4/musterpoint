import os, sys

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from gi.repository import GLib
import musterpoint.gui as g
from musterpoint import handover as h, core
from gi.repository import Gtk

live = {}
g.live_sessions = lambda *a, **k: dict(live)
core.live_sessions = g.live_sessions
calls = []
h.never = lambda s, lv: ""
h.start = lambda s, live=None, path="": (calls.append(("start", s["id"])), (True, "asked", F))[1]
h.go_on = lambda s, p, *a, **k: (calls.append(("part2", s["id"])), (True, "opened"))[1]
F = H + "/ho.md"
h.QUIET = 0
w = g.Sessions()
w.check_hand.set_active(False)
w.ask_handover = lambda *a: {"file": "", "check": False, "notes": ""}
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.confirm = lambda *a, **k: (calls.append(("asked", a[0][:40])), True)[1]


def step1():
    s = w.sessions[0]
    w.S = s
    w.view.get_selection().unselect_all()
    for r in w.sort:
        if r[g.C_ID] == s["id"]:
            w.view.get_selection().select_iter(r.iter)
    w.on_handover()
    GLib.timeout_add(1500, step2)


def step2():
    s = w.S
    e = g.load_state()["handovers"][s["id"]]
    assert e["phase"] == "" and calls[0][0] == "start", (e, calls)
    globals().__setitem__("F", e["path"])
    w.show_details()
    print(
        "pills:",
        [
            c.get_text() if hasattr(c, "get_text") else c.get_child().get_text()
            for c in w.d_pills.get_children()
        ],
    )
    w.tick()
    assert ("part2", s["id"]) not in calls
    open(F, "w").write("\n".join("# " + x + "\nok" for x in h.SECTIONS) + "\n" + h.END)
    live[s["id"]] = {
        "status": "busy",
        "remote": False,
        "tmux": "",
        "name": "n",
        "pid": 1,
        "kind": "interactive",
        "cwd": "",
        "waitingFor": "",
    }
    w.tick()
    assert ("part2", s["id"]) not in calls
    live[s["id"]]["status"] = "idle"
    w.tick()
    w.tick()
    w.check_handovers(dict(live))
    assert sum(c[0] == "part2" for c in calls) == 1, calls
    assert g.load_state()["handovers"] == {}
    assert "part 2 has opened" in w.hand_done[-1][1]
    m = w.context_menu()
    assert any("Hand over" in (i.get_label() or "") for i in m.get_children())
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, step1)
GLib.timeout_add_seconds(25, lambda: os._exit(3))
Gtk.main()
