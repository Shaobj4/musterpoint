import os, sys, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import musterpoint.gui as g
from musterpoint import claims, core, todo
from gi.repository import Gtk

live = {}
g.live_sessions = lambda *a, **k: dict(live)
open(g.TODO_FILE, "w").write("# T\n## A\n- [ ] Do: one\n- [ ] Decide: tea?\n")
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


texts = lambda: [l.get_text() for l in find(w.needs_box, Gtk.Label, [])]


def go():
    w.view_key = "needs"
    st = core.load_state()
    ss = [x for x in w.sessions if core.waiting_items(x, st)]
    s, q = ss[0], ss[1]
    it = core.waiting_items(s, st)[0]
    iq = core.waiting_items(q, st)[0]
    w.render_needs()
    assert "Add to my to-do list" in texts()
    ok = g.add_to_todo
    g.add_to_todo = lambda *a: "not saved: disk full"
    w.send_todo(s, it)
    assert (
        it in core.waiting_items(s, core.load_state()) and "still here" in w.needs_note
    ), "failed save keeps the item"
    g.add_to_todo = ok
    w.send_todo(s, it)
    assert (
        it not in core.waiting_items(s, core.load_state())
        and it in open(g.TODO_FILE).read()
        and "to-do list" in texts()[1]
        and "Nothing was sent" in texts()[1]
    ), texts()[:3]
    e = Gtk.Entry(text="green")
    w.claim(q, iq, "answer", e)
    t = texts()
    assert "waits until you open" in t[1]
    i = next(n for n, x in enumerate(t) if x == "Answered and being checked")
    assert i < 4, ("box is at the top", i)
    a = [x for x in todo.load(g.TODO_FILE) if x["text"] == "Do: one"][0]
    w.todo_do(todo.answer, a, "ticked", "did")
    assert "No session was told" in texts()[1] and "bottom of this page" in texts()[1]
    b = [x for x in todo.load(g.TODO_FILE) if "tea" in x["text"]][0]
    w.todo_do(todo.answer, b, "x", "yes")
    assert "bottom of this page" not in texts()[1]
    w.todo_do(todo.answer, b, "x", "again")
    assert "Not saved" in texts()[1]
    core.update_state(
        lambda st: st["claims"].update(
            old={
                "sid": "x",
                "item": "finished",
                "how": "did",
                "text": "",
                "state": "confirmed",
                "when": 9e9,
                "evidence": "",
                "section": "",
            }
        )
    )
    w.render_needs()
    t = texts()
    assert next(n for n, x in enumerate(t) if "green" in x) < next(
        n for n, x in enumerate(t) if "finished" in x
    ), "unfinished first"
    sel = w.view.get_selection()
    sel.unselect_all()
    n = 0
    for r in w.sort:
        if n < 2:
            sel.select_iter(r.iter)
            n += 1
    m = w.context_menu()
    L = {i.get_label(): i.get_sensitive() for i in m.get_children() if i.get_label()}
    assert any("none of these is open" in k and not v for k, v in L.items()) and any(
        "select just one" in k for k in L
    ), list(L)
    ids = w.selected_ids()
    live[ids[0]] = {
        "status": "idle",
        "remote": False,
        "tmux": "",
        "name": "",
        "pid": 1,
        "kind": "interactive",
        "cwd": "",
        "waitingFor": "",
    }
    w.live = dict(live)
    m = w.context_menu()
    assert any(
        i.get_label() == "✉ Send a message to the open ones…" and i.get_sensitive() for i in m.get_children()
    )
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(30, lambda: os._exit(3))
Gtk.main()
