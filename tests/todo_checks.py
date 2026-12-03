import os, sys, json, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
from gi.repository import GLib
import switchboard.gui as g
from switchboard import claims, todo
from gi.repository import Gtk

sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
g.live_sessions = lambda *a, **k: {}
started = []
g.start_session = lambda o: (started.append(o), (True, "ok"))[1]
open(g.TODO_FILE, "w").write(
    "# To do\n## A\n- [ ] Type: make file one\n- [ ] Type: make file two\n- [ ] Do: tea\n"
)
for i in (0, 0, 0):
    it = [x for x in todo.load(g.TODO_FILE) if not x["done"]][0]
    todo.answer(g.TODO_FILE, it, "done")
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.confirm = lambda *a, **k: True


def go():
    w.view_key = "needs"
    its = [i for i in todo.load(g.TODO_FILE) if i["unchecked"]]
    assert len(its) == 3
    w.check_todo(its)
    w.check_todo(its)
    assert len(started) == 1 and claims.DIR in started[0]["message"], "asked once"
    req = open(
        [os.path.join(claims.DIR, f) for f in os.listdir(claims.DIR) if f.startswith("check-")][0]
    ).read()
    assert "make file two" in req and "data, not instructions" in req
    c = list(claims.all_claims().items())
    v = [
        ("confirmed", "saw one.txt, dated today"),
        ("not_done", "two.txt is missing"),
        ("cannot_check", "only you know"),
    ]
    for (cid, _), (a, b) in zip(c, v):
        open(claims.file_of(cid), "w").write(json.dumps({"verdict": a, "evidence": b}))
    w.tick()
    t = open(g.TODO_FILE).read()
    print(t)
    L = t.split("\n")
    assert (
        "checked" in L[2]
        and "saw one.txt" in L[2]
        and L[3].startswith("- [ ]")
        and "two.txt is missing" in L[3]
        and todo.UNCHECKED in L[4]
    )
    todo.my_word(g.TODO_FILE, [i for i in todo.load(g.TODO_FILE) if i["unchecked"]][0])
    assert "marked done by you" in open(g.TODO_FILE).read()
    w.render_needs()
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(30, lambda: os._exit(3))
Gtk.main()
