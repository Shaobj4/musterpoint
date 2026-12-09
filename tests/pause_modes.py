"""Pause all (the computer stays on), restart and reopen, and restart without reopening.
Nothing here closes a real session or restarts the computer: those steps are stand-ins."""
import json, os, sys, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import musterpoint.gui as g
from musterpoint import core
from gi.repository import Gtk, Gdk

ss = core.all_sessions()
open_ids = [ss[0]["id"], ss[1]["id"]]
live = {i: {"status": "idle", "remote": False, "tmux": "", "name": "n", "pid": 1, "kind": "interactive",
            "cwd": "", "waitingFor": "", "bridge": "", "since": 0} for i in open_ids}
g.live_sessions = lambda *a, **k: {k: dict(v) for k, v in live.items()}
core.live_sessions = g.live_sessions
plan = lambda *_a: [{"id": i, "title": "t", "cwd": "/", "status": "idle", "tmux": "", "pid": 1, "remote": False,
                     "scratch": 0} for i in live]
g.pause_plan = plan
closed, restarts, launched = [], [], []
g.close_session = lambda p: (closed.append(p["id"]), live.pop(p["id"], None), (True, "closed"))[2]
g.do_reboot = lambda: (restarts.append(1), "restart asked for")[1]
g.can_reboot = lambda: "yes"
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.show_all()
w.launch = lambda ids: launched.extend(ids)
time.sleep = lambda s: None                            # the countdown, at once


def dialog():
    return [x for x in Gtk.Window.list_toplevels() if isinstance(x, Gtk.Dialog) and x.get_visible()]


def answer_first(mode_check, then):
    def f():
        d = dialog()[0]
        assert [k for k, rb in w.p_mode.items() if rb.get_active()] == [mode_check], "the menu's choice is ticked"
        x = d.get_window()
        Gdk.pixbuf_get_from_window(x, 0, 0, x.get_width(), x.get_height()).savev(H + f"/{mode_check}.png", "png", [], [])
        d.response(Gtk.ResponseType.OK)
        GLib.timeout_add(1500, then)
        return False
    return f


def one():
    GLib.timeout_add(900, answer_first("pause", two))
    w.on_pause_reboot("pause")


def two():
    assert sorted(closed) == sorted(open_ids) and not restarts, "paused, not restarted"
    assert not os.path.exists(core.REOPEN_FLAG), "nothing reopens by itself"
    st = core.load_state()
    assert sorted(st["paused"]["ids"]) == sorted(open_ids)
    w.live = {}
    w.update_summary()
    assert w.banner.get_visible() and "paused" in w.banner_lbl.get_text(), w.banner_lbl.get_text()
    for d in dialog():
        d.response(Gtk.ResponseType.CANCEL)           # "Close" on the finished window
    w.on_banner(w.banner, 1)                          # Reopen them all
    assert sorted(launched) == sorted(open_ids) and "paused" not in core.load_state()
    # restart, and reopen afterwards
    closed.clear()
    launched.clear()
    for i in open_ids:
        live[i] = dict(live.get(i) or {"status": "idle", "remote": False, "tmux": "", "name": "n", "pid": 1,
                                       "kind": "interactive", "cwd": "", "waitingFor": "", "bridge": "", "since": 0})
    GLib.timeout_add(900, answer_first("reopen", three))
    w.on_pause_reboot()


def three():
    assert len(restarts) == 1 and os.path.exists(core.REOPEN_FLAG), "restarted, and they reopen after"
    rec = json.load(open(core.REOPEN_FLAG))
    assert sorted(x["id"] for x in rec["sessions"]) == sorted(open_ids)
    for d in dialog():
        d.destroy()
    core.disarm_reopen()
    for i in open_ids:
        live[i] = {"status": "idle", "remote": False, "tmux": "", "name": "n", "pid": 1, "kind": "interactive",
                   "cwd": "", "waitingFor": "", "bridge": "", "since": 0}
    core.snapshot()
    assert os.path.exists(core.OPEN_SET)
    GLib.timeout_add(900, pick_reboot)
    w.on_pause_reboot()


def pick_reboot():
    w.p_mode["reboot"].set_active(True)
    d = dialog()[0]
    d.response(Gtk.ResponseType.OK)
    GLib.timeout_add(1500, four)
    return False


def four():
    assert len(restarts) == 2, "restarted"
    assert not os.path.exists(core.REOPEN_FLAG), "nothing reopens by itself"
    assert not os.path.exists(core.OPEN_SET) and not os.path.exists(core.PREV_SET), "nothing is offered either"
    assert core.before_reboot(ss)[0] == []
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, one)
GLib.timeout_add_seconds(40, lambda: os._exit(3))
Gtk.main()
