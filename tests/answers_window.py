import os, sys, json

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from gi.repository import GLib
import switchboard.gui as g
from switchboard import handover as h, claims, core, nextmsg
from gi.repository import Gtk
import traceback

sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
live = {}
g.live_sessions = lambda *a, **k: dict(live)
typed = []
h.type_into = lambda lv, t: (typed.append(t), (True, "asked"))[1]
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


def texts():
    return " | ".join(l.get_text() for l in find(w.needs_box, Gtk.Label, []))


def go():
    w.view_key = "needs"
    st = core.load_state()
    w.S = s = next(x for x in w.sessions if core.waiting_items(x, st))
    w.item = it = core.waiting_items(s, st)[0]
    w.render_needs()
    n = w.needs_count()
    e = [x for x in find(w.needs_box, Gtk.Entry, [])]
    assert e, "answer boxes"
    row = w._answer_row(s, it)
    ent = find(row, Gtk.Entry, [])[0]
    b = [x for x in find(row, Gtk.Button, [])]
    ent.set_text("my proof note")
    b[1].emit("clicked")
    assert w.needs_count() == n - 1 and "waiting for its session" in texts(), texts()[-300:]
    w.tick()
    GLib.timeout_add(500, closed)


def closed():
    assert not typed, "closed session: nothing typed"
    s = w.S
    live[s["id"]] = {
        "status": "idle",
        "remote": False,
        "tmux": "t.%1",
        "name": "n",
        "pid": 1,
        "kind": "interactive",
        "cwd": "",
        "waitingFor": "",
    }
    w.tick()
    GLib.timeout_add(900, sent)


def sent():
    assert len(typed) == 1 and "my proof note" in typed[0]
    assert "no reply yet" in texts()
    w.tick()
    GLib.timeout_add(600, reply)


def reply():
    assert len(typed) == 1, "only once"
    cid = next(iter(claims.all_claims()))
    open(claims.file_of(cid), "w").write(
        json.dumps({"verdict": "not_done", "evidence": "<i>nothing there</i> & more"})
    )
    w.tick()
    assert (
        w.item in core.waiting_items(w.S, core.load_state())
        and "not done" in texts()
        and "<i>nothing there</i>" in texts()
    )
    o = nextmsg.suggest(w.S, live[w.S["id"]])
    print([x[0] for x in o])
    assert all("\n" not in x[1] for x in o)
    sel = w.view.get_selection()
    sel.unselect_all()
    for r in w.sort:
        if r[g.C_ID] == w.S["id"]:
            sel.select_iter(r.iter)
    w.live = dict(live)
    GLib.timeout_add(700, drive, Gtk.ResponseType.CANCEL)
    w.on_next()
    assert len(typed) == 1, "cancel sends nothing"
    GLib.timeout_add(700, drive, Gtk.ResponseType.OK)
    w.on_next()
    GLib.timeout_add(700, end)


def drive(resp):
    d = [x for x in Gtk.Window.list_toplevels() if x.get_title() == "Next message" and x.get_visible()][0]
    tv = find(d, Gtk.TextView, [])[0]
    tv.get_buffer().set_text("edited by me")
    d.response(resp)


def end():
    assert typed[-1] == "edited by me"
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(30, lambda: os._exit(3))
Gtk.main()
