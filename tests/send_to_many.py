import os, sys

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from gi.repository import GLib
import musterpoint.gui as g
from musterpoint import handover as h
from gi.repository import Gtk

mk = lambda st: {
    "status": st,
    "remote": False,
    "tmux": "t.%1",
    "name": "n",
    "pid": 1,
    "kind": "interactive",
    "cwd": "",
    "waitingFor": "",
}
live = {}
g.live_sessions = lambda *a, **k: dict(live)
typed = []
said = []
h.type_into = lambda lv, t: (
    (typed.append(t), (True, "asked"))[1] if lv["status"] == "idle" else (False, "it is busy working")
)
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.say = lambda t: said.append(t)


def go():
    a, b, c = [s["id"] for s in w.sessions[:3]]
    live.update({a: mk("idle"), b: mk("busy"), c: mk("idle")})
    w.live = dict(live)
    del live[c]  # closes between picking and sending
    w.send_to([a, b, c], "Please carry on.")
    GLib.timeout_add(
        1200,
        end,
    )


def end():
    print("typed:", typed)
    print("\n".join(said[-5:]))
    sel = w.view.get_selection()
    sel.unselect_all()
    for r in w.sort:
        if r[g.C_ID] == w.sessions[0]["id"]:
            sel.select_iter(r.iter)
    m = w.context_menu()
    it = [(i.get_label(), i.get_sensitive()) for i in m.get_children() if "Send a message" in i.get_label()]
    print(it)
    w.live = {}
    m = w.context_menu()
    assert [not i.get_sensitive() for i in m.get_children() if "Send a message" in i.get_label()] == [True]
    w.live = dict(live)
    GLib.timeout_add(800, drive)
    w.on_send()
    assert len(typed) == 1
    print("ALL PASSED")
    os._exit(0)


def drive():
    d = [x for x in Gtk.Window.list_toplevels() if x.get_title() == "Send a message"][0]
    d.set_accept_focus(False)

    def find(x, t, o):
        if isinstance(x, t):
            o.append(x)
        if isinstance(x, Gtk.Container):
            for k in x.get_children():
                find(k, t, o)
        return o

    cb = find(d, Gtk.ComboBoxText, [])[0]
    cb.set_active(1)
    assert find(d, Gtk.Entry, [])[0].get_text() == w.READY_MADE[0]
    d.response(Gtk.ResponseType.CANCEL)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(25, lambda: os._exit(3))
Gtk.main()
