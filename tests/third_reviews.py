"""Found by the GPT and Gemini reviews of 0.9.7."""
import json, os, sys, time, threading, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import switchboard.gui as g
from switchboard import core, family, handover as h
from gi.repository import Gtk

# 1 a session that closes while the text goes in never gets Enter
calls = []
h.core._input_box = lambda t: "hello"
h.core._box_empty = lambda p: True                  # a pretend terminal only: never a real one
h.core._owns = lambda pane, pid: True
h.core._screen = lambda p: "hello"
h.core.live_sessions = lambda: {}                   # it has gone


class R:
    returncode, stdout, stderr = 0, "0 123", ""


h.subprocess = type("S", (), {"run": staticmethod(lambda a, **k: (calls.append(a), R)[1])})
h._inside = lambda a, b: True
r = h._type({"status": "idle", "pid": 7, "tmux": "t.%1"}, "%1", "hello")
assert not r[0] and "closed" in r[1] and not any(a[-1] == "Enter" for a in calls) and any(a[-1] == "C-u" for a in calls), (r, calls)
importlib = __import__("importlib")
importlib.reload(h)
importlib.reload(core) if False else None
live = {}
g.live_sessions = lambda *a, **k: dict(live)
core.live_sessions = g.live_sessions
ss = sorted(core.all_sessions(), key=lambda x: -x["mtime"])
closed, launched = [], []
# 2 two parts of a binned session still form one family
gone = "99999999-9999-4999-8999-999999999999"
family.link(ss[2]["id"], gone)
family.link(ss[4]["id"], gone)
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.show_all()


def go():
    w._dst = (0, None)
    w.find_families()
    f2, f4 = w._fam.get(ss[2]["id"]), w._fam.get(ss[4]["id"])
    assert f2 and f4 and f2[2] == 2 and f2[1] != f4[1], (f2, f4)
    # 2b part 2 leads its family even when part 1 was used more recently
    older, newer = ss[6], ss[7]                     # ss is newest first: ss[6] is the more recent
    family.link(newer["id"], older["id"])           # yet "newer" carries on from "older"
    w._dst = (0, None)
    w.find_families()
    assert w._fam[newer["id"]][1] and not w._fam[older["id"]][1], "the end of the chain leads"
    # 3 describe-it results are shown even from another page; only matched words are highlighted
    for r in w.nav.get_children():
        if getattr(r, "key", "") == "today":
            w.nav.select_row(r)
    w.gist.set_active(True)
    w._meaning_found([(ss[0]["id"], 90, "plain words from a conversation")], 0)
    assert w.view_key == "all", "back to the list"
    t = next(r[g.C_TITLE_MK] for r in w.store if r[g.C_ID] == ss[0]["id"])
    assert "90% match" in t and "foreground" not in t, t
    w._gist_found(["photos"], "test", [(ss[0]["id"], ["photos"], "a «photos» line")])
    t = next(r[g.C_TITLE_MK] for r in w.store if r[g.C_ID] == ss[0]["id"])
    assert "1 of the words" in t and "foreground" in t
    w.gist.set_active(False)
    # 4 pausing stopped half-way reopens what was already closed
    open_ids = [ss[0]["id"], ss[1]["id"], ss[3]["id"]]
    for i in open_ids:
        live[i] = {"status": "idle", "remote": False, "tmux": "", "name": "n", "pid": 1, "kind": "interactive",
                   "cwd": "", "waitingFor": "", "bridge": "", "since": 0}
    g.pause_plan = lambda *_a: [{"id": i, "title": "t", "cwd": "/", "status": "idle", "tmux": "", "pid": 1,
                                 "remote": False, "scratch": 0} for i in live]
    closed.clear()
    launched.clear()
    stop_after = threading.Event()

    def close(p):
        closed.append(p["id"])
        live.pop(p["id"], None)
        stop_after.set()
        time.sleep(0.4)
        return True, "closed"
    g.close_session = close
    g.do_reboot = lambda: "should not happen"
    w.launch = lambda ids: launched.extend(ids)
    w.run_pause(g.pause_plan(), False, "reopen")
    GLib.timeout_add(150, lambda: press_cancel(stop_after))


def press_cancel(ev):
    if not ev.is_set():
        return True
    d = [x for x in Gtk.Window.list_toplevels() if isinstance(x, Gtk.Dialog) and x.get_visible()][0]
    d.emit("delete-event", Gdk.Event.new(Gdk.EventType.DELETE))
    GLib.timeout_add(1500, lambda: done(d))
    return False


def done(d):
    import switchboard.gui as gg
    assert not os.path.exists(core.REOPEN_FLAG), "nothing reopens after a restart that won't happen"
    assert closed and len(closed) < 3, ("stopped part-way", closed)
    assert sorted(launched) == sorted(closed), ("what was closed is reopened", closed, launched)
    print("ALL PASSED")
    os._exit(0)


from gi.repository import Gdk
GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(40, lambda: os._exit(3))
Gtk.main()
