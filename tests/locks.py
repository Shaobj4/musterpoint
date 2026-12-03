import os, sys, json, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import switchboard.gui as g
from switchboard import todo, claims, core, handover as h
from gi.repository import Gtk, Gdk

live = {}
g.live_sessions = lambda *a, **k: dict(live)
h.QUIET = 0
open(g.TODO_FILE, "w").write("# T\n## A\n- [ ] Do: one\n- [ ] Do: two\n- [ ] Do: three\n")
w = g.Sessions()
w.check_hand.set_active(False)
w.set_accept_focus(False)
w.set_focus_on_map(False)
said = []
w.say = lambda t: said.append(t)


def find(x, t, o):
    if isinstance(x, t):
        o.append(x)
    if isinstance(x, Gtk.Container):
        for k in x.get_children():
            find(k, t, o)
    return o


def ents():
    return [e for e in find(w.needs_box, Gtk.Entry, []) if "to-do" in (e.get_placeholder_text() or "")]


def go():
    w.view_key = "needs"
    w.todo_open.add("Do")
    w.render_needs()
    e = ents()
    assert len(e) == 3
    e[0].set_text("first words")
    e[1].set_text("keep me")
    row = e[0].get_parent()
    b = [x for x in find(row, Gtk.Button, [])]
    b[-1].emit("clicked")
    t = open(g.TODO_FILE).read()
    assert "answered" in t and "first words" in t, "I did it keeps the words"
    e = ents()
    assert len(e) == 2 and [x.get_text() for x in e] == ["keep me", ""], "other drafts kept"
    it = [i for i in todo.load(g.TODO_FILE) if not i["done"]][0]
    s = open(g.TODO_FILE).read()
    open(g.TODO_FILE, "w").write(s.replace("Do: two", "Do: two changed"))
    e[0].emit("activate")
    assert any("not saved" in x for x in said) and w.drafts, "failed save keeps the words"
    open(g.TODO_FILE, "ab").write(b"- [ ] Do: odd \xff\n")
    w.render_needs()
    assert w.tick() is True
    import switchboard.gui as G

    old = w._tick
    w._tick = lambda: 1 / 0
    assert w.tick() is True and w.tick() is True and sum("refresh problem" in x for x in said) == 1
    w._tick = old

    class B(Gtk.Button):
        pass

    x = B()
    x.gone = False
    x.connect("destroy", lambda *_: setattr(w, "gone", True))
    w.needs_box.add(x)
    w.render_needs()
    assert getattr(w, "gone", False), "old rows destroyed"
    ev = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
    calls = []
    w.searchbar.handle_event = lambda e: calls.append(1) or True

    class E:
        state = Gdk.ModifierType(0)
        keyval = Gdk.KEY_a
        string = "a"

    w.get_focus = lambda: ents()[0]
    assert w.on_window_key(None, E) is False and not calls
    w.get_focus = lambda: None
    w.on_window_key(None, E)
    assert calls, "search still works elsewhere"
    s = w.sessions[0]
    F = H + "/ho.md"
    open(F, "w").write("\n".join("# " + q + "\nok" for q in h.SECTIONS) + "\n" + h.END)
    tries = []
    h.go_on = lambda *a, **k: (tries.append(1), (False, "no terminal"))[1]
    core.update_state(lambda st: st["handovers"].__setitem__(s["id"], {"path": F, "asked": 1}))
    mk = lambda st: {
        "status": st,
        "remote": False,
        "tmux": "",
        "name": "n",
        "pid": 1,
        "kind": "interactive",
        "cwd": "",
        "waitingFor": "",
    }
    w.check_handovers({s["id"]: mk("waiting")})
    assert not tries, "stopped at a question: wait"
    w.check_handovers({s["id"]: mk("idle")})
    w.check_handovers({s["id"]: mk("idle")})
    assert len(tries) == 1 and core.load_state()["handovers"][s["id"]]["failed"] == "no terminal"
    sel = w.view.get_selection()
    sel.unselect_all()
    for r in w.sort:
        if r[g.C_ID] == s["id"]:
            sel.select_iter(r.iter)
    w.confirm = lambda *a, **k: True
    w.on_handover()
    w.check_handovers({s["id"]: mk("idle")})
    assert len(tries) == 2, "retry works"
    core.update_state(lambda st: st["lost"].update(ids=[]))
    g.before_reboot = lambda ss: ([x["id"] for x in ss[:2]], "test")
    w.live = {}
    w.update_summary()
    assert w.banner.get_visible()
    w.on_banner(None, 2)
    w.update_summary()
    assert not w.banner.get_visible(), "dismiss lasts"
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(30, lambda: os._exit(3))
Gtk.main()
