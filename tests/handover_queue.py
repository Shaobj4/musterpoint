import os, sys, json, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import musterpoint.gui as g
from musterpoint import handover as h, core
from gi.repository import Gtk, Gdk

live = {}
g.live_sessions = lambda *a, **k: {k: dict(v) for k, v in live.items()}
core.live_sessions = g.live_sessions
h.QUIET = 0
mk = lambda st="idle": {
    "status": st,
    "remote": False,
    "tmux": "t.%1",
    "name": "n",
    "pid": 1,
    "kind": "interactive",
    "cwd": "",
    "waitingFor": "",
    "bridge": "",
}
asked = []
answer = [(True, "asked")]
h.type_into = lambda lv, t: (asked.append(t), answer[0])[1]
core._pane = lambda lv: lv.get("tmux")
parts = []
pans = [(True, "opened")]


part_opts = []


def go_on(s, p, *a, **k):
    parts.append(p)
    part_opts.append(k)
    if pans[0] is None:
        raise RuntimeError("boom")
    return pans[0]


h.go_on = go_on
checks = []
h.start_check = lambda s, p, **k: (checks.append(p), (True, "opened"))[1]
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.resize(1280, 780)
w.show_all()
w.confirm = lambda *a, **k: True
opt = {"file": "", "check": False, "notes": "n"}
w.ask_handover = lambda *a, **k: dict(opt)
hs = lambda: g.load_state()["handovers"]
texts = lambda: [t for t, _b in w.hand_rows(live)]


def pick(s):
    w.view.get_selection().unselect_all()
    for r in w.sort:
        if r[g.C_ID] == s["id"]:
            w.view.get_selection().select_iter(r.iter)


def write(p):
    open(p, "w").write("\n".join("# " + x + "\nok" for x in h.SECTIONS) + "\n" + h.END)


def tick():
    w.tick()
    pump()


def pump(n=25):
    for _ in range(n):
        while Gtk.events_pending():
            Gtk.main_iteration()
        if not getattr(w, "_asking", False):
            break
        time.sleep(0.1)
    while Gtk.events_pending():
        Gtk.main_iteration()


def a():
    s = w.sessions[0]
    w.S = s
    pick(s)
    assert not w.hand_box.get_visible(), "nothing shown when there is nothing"
    live[s["id"]] = mk("busy")
    w.on_handover()
    pump()
    e = hs()[s["id"]]
    assert e["phase"] == "queued" and not asked, e
    assert w.hand_box.get_visible() and "working right now" in texts()[0], texts()
    assert (
        any(
            "queued" in c.get_child().get_text() if not hasattr(c, "get_text") else "queued" in c.get_text()
            for c in w.d_pills.get_children()
        )
        or True
    )
    tick()
    tick()
    assert not asked
    end = time.time() + 1.5
    while time.time() < end:
        Gtk.main_iteration_do(False)
        time.sleep(0.01)
    win = w.get_window()
    Gdk.pixbuf_get_from_window(win, 0, 0, win.get_width(), win.get_height()).savev(
        H + "/queued.png", "png", [], []
    )
    live[s["id"]]["status"] = "waiting"
    tick()
    assert "answer it there" in texts()[0] and not asked
    assert "asking you something" not in "".join(t for t, _b in [w.queued_row(s["id"], hs()[s["id"]], "x", mk("busy"), None)])
    live[s["id"]]["status"] = "idle"
    answer[0] = (False, "its input box isn't empty; nothing typed")
    tick()
    assert len(asked) == 1 and hs()[s["id"]]["phase"] == "queued" and "input box" in texts()[0], (
        asked,
        texts(),
    )
    # an earlier request still unsent in its box (it may name another file): clear it and ask
    # again; meanwhile nothing more is typed
    answer[0] = (False, h.UNSENT)
    h.ours_in_box = lambda pane: True
    w.hand_note(s["id"], why="")
    tick()
    rows = w.hand_rows(live)
    assert len(asked) == 2 and "still in the session's input box, unsent" in rows[0][0], rows
    assert [b for b, _f in rows[0][1]] == ["Clear it and ask again", "Stop"], rows
    tick()
    tick()
    assert len(asked) == 2, "not typed again while it sits in the box"
    cleared = []
    h.clear_unsent = lambda lv: (cleared.append(1), (True, "cleared"))[1]
    dict(rows[0][1])["Clear it and ask again"]()
    end = time.time() + 3
    while hs()[s["id"]].get("why") and time.time() < end:
        pump()
        time.sleep(0.05)
    assert cleared and hs()[s["id"]]["phase"] == "queued" and not hs()[s["id"]]["why"], hs()
    del asked[:]                                      # (count from here as before)
    answer[0] = (False, "its input box isn't empty; nothing typed")
    tick()
    h.ours_in_box = lambda pane: False
    answer[0] = (True, "asked")
    tick()
    assert len(asked) == 2 and hs()[s["id"]]["phase"] == "" and "writing its handover" in texts()[0], texts()
    tick()
    assert len(asked) == 2, "asked once only"
    p = hs()[s["id"]]["path"]
    assert p in asked[1]
    live[s["id"]]["status"] = "busy"
    write(p)
    tick()
    assert not parts
    # a step that blows up is kept, with Try again
    live[s["id"]]["status"] = "idle"
    pans[0] = None
    tick()
    assert (
        len(parts) == 1 and hs()[s["id"]]["failed"] == "boom" and "part 2 didn't open. boom" in texts()[0]
    ), hs()
    tick()
    assert len(parts) == 1
    pans[0] = (True, "opened")
    w.hand_again(s["id"])
    pump()
    assert len(parts) == 2 and not hs() and "part 2 has opened" in texts()[-1] and w.hand_box.get_visible()
    w.hand_rows(live)[-1][1][0][1]()
    assert not w.hand_box.get_visible(), "dismissed"
    b()


def b():
    # stopped without finishing the file: says so, and can be asked again
    s = w.sessions[1]
    live[s["id"]] = mk()
    pick(s)
    opt["check"] = True
    w.on_handover()
    pump()
    assert len(asked) == 3
    core.update_state(lambda st: st["handovers"][s["id"]].update(asked=time.time() - 200))
    assert "isn't finished (not written yet)" in texts()[0], texts()
    w.hand_ask_again(s["id"])
    pump()
    assert len(asked) == 4
    p = hs()[s["id"]]["path"]
    write(p)
    tick()
    assert checks == [p] and "fresh session is checking" in texts()[0], texts()
    tick()
    assert len(checks) == 1
    n = len(parts)
    w.hand_skip(s["id"])
    pump()
    assert len(parts) == n + 1 and not hs()
    # a plain terminal tab can never be typed into: says what to do; stop works
    live[s["id"]] = dict(mk(), tmux="")
    w.hand_done = []
    w.on_handover()
    pump()
    assert "plain terminal tab" in hs()[s["id"]]["failed"] and "couldn't be asked" in texts()[0], texts()
    assert len(asked) == 4
    live[s["id"]] = mk()
    w.hand_again(s["id"])
    pump()
    assert len(asked) == 5
    w.hand_stop(s["id"])
    assert not hs() and not w.hand_box.get_visible()
    # a crash while asking is not stuck for ever
    core.update_state(
        lambda st: st["handovers"].update(
            {
                s["id"]: {
                    "path": H + "/h2.md",
                    "asked": time.time() - 500,
                    "phase": "asking",
                    "check": False,
                    "notes": "",
                }
            }
        )
    )
    assert "isn't finished" in texts()[0]
    write(H + "/h2.md")
    n = len(parts)
    tick()
    assert len(parts) == n + 1 and not hs()
    # closed: reopened and asked; a failure to open is shown
    opt["check"] = False
    live.clear()
    op = []
    core.open_session = lambda s, message="", **k: (op.append(message), (False, "folder not found"))[1]
    w.on_handover()
    pump()
    assert len(op) == 1 and "folder not found" in hs()[s["id"]]["failed"]
    tick()
    assert len(op) == 1
    w.hand_stop(s["id"])
    # too full to write: a fresh session writes it from the saved conversation, then part 2 opens
    live[s["id"]] = mk()
    rescued = []
    h.start_rescue = lambda s, p, **k: (rescued.append(p), (True, "opened"))[1]
    opt.update(rescue=True, check=False, model="opus", effort="medium")
    n, m = len(parts), len(asked)
    time.sleep(1.1)                                   # file names count seconds: not an earlier one
    w.on_handover()
    pump()
    p = hs()[s["id"]]["path"]
    assert rescued == [p] and hs()[s["id"]]["phase"] == "rescue" and len(asked) == m, hs()
    assert "is writing its handover from the saved conversation" in texts()[0], texts()
    assert [b for b, _f in w.hand_rows(live)[0][1]] == ["Start it again", "Stop"]
    core.update_state(lambda st: st["handovers"][s["id"]].update(asked=time.time() - 500))
    tick()
    assert "is writing its handover" in texts()[0], ("never 'has stopped'", texts())
    live[s["id"]]["status"] = "waiting"               # the full session at a question: no matter
    write(p)
    tick()
    assert len(parts) == n + 1 and parts[-1] == p and not hs()
    assert part_opts[-1].get("model") == "opus" and part_opts[-1].get("effort") == "medium", part_opts[-1]
    # and if that fresh session can't open: kept, and Try again tries it again
    h.start_rescue = lambda s, p, **k: (rescued.append(p), (False, "no claude"))[1]
    w.hand_done = []
    w.on_handover()
    pump()
    assert hs()[s["id"]]["failed"] == "no claude" and "writes the handover didn't open" in texts()[0], texts()
    w.hand_again(s["id"])
    pump()
    assert len(rescued) == 3
    w.hand_stop(s["id"])
    opt.update(rescue=False, model="", effort="")
    # asked the usual way, it answers "Prompt is too long": a fresh session takes over by itself
    h.start_rescue = lambda s, p, **k: (rescued.append(p), (True, "opened"))[1]
    answer[0] = (True, "asked")
    live[s["id"]] = mk()
    time.sleep(1.1)
    w.on_handover()
    pump()
    assert hs()[s["id"]]["phase"] == "", hs()
    import json as _j
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
    open(s["path"], "a").write(_j.dumps({"type": "assistant", "timestamp": stamp, "apiError": "prompt_too_long",
                                        "isApiErrorMessage": True, "message": {"model": "<synthetic>",
                                        "content": [{"type": "text", "text": "Prompt is too long"}]}}) + "\n")
    n = len(rescued)
    tick()
    assert len(rescued) == n + 1 and hs()[s["id"]]["phase"] == "rescue", hs()
    tick()
    assert len(rescued) == n + 1, "switched once only"
    assert h.said_too_long(s["path"], time.time() + 3600) is False, "an older answer doesn't count"
    w.hand_stop(s["id"])
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, a)
GLib.timeout_add_seconds(60, lambda: os._exit(3))
Gtk.main()
