"""Found by the review before 0.9.0: the to-do file, the Remote Control setting, rewritten chats, late searches."""
import json, os, sys, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import switchboard.gui as g
from switchboard import claims, core, handover, newsession, pickup, search
core.OPENING = 0  # these tests open the same session many times
from gi.repository import Gtk

live = {}
g.live_sessions = lambda *a, **k: dict(live)
core.live_sessions = g.live_sessions
s = core.all_sessions()[0]
# the to-do file: the same words from two sessions are two tasks; an edit made meanwhile is kept
todo = core.TODO_FILE
assert todo.startswith(H)
assert "added" in core.add_to_todo("One", "Run the tests") and "added" in core.add_to_todo("Two", "Run the tests")
assert "already" in core.add_to_todo("Two", "Run the tests") and open(todo).read().count("- [ ] Run the tests") == 2
real_chmod = os.chmod


def meddle(p, m, **k):
    if os.path.basename(p).startswith("tmp"):
        with open(todo, "a") as fh:
            fh.write("my own line\n")
    return real_chmod(p, m, **k)


os.chmod = meddle
r = core.add_to_todo("One", "Another")
os.chmod = real_chmod
assert "same moment" in r and "my own line" in open(todo).read() and "Another" not in open(todo).read(), r
assert "added" in core.add_to_todo("One", "Another")
# Remote Control switched off in the settings is off everywhere
core.CLAUDE = "/bin/true"
got = []
core._launch = lambda c, *a, **k: (got.append(c), (True, "ok"))[1]
hand = H + "/h.md"
with open(hand, "w") as fh:
    fh.write("word " * 60)
os.makedirs(H + "/w", exist_ok=True)
s["cwd"] = H + "/w"


def all_ways():
    got.clear()
    core.open_session(s)
    core.start_session({"cwd": s["cwd"], "name": "n"})
    handover.go_on(s, hand, mine=True)
    handover.start_check(s, hand)
    pickup.do(s, {"kind": "read", "show": "Read " + hand, "cwd": s["cwd"]})
    pickup.do(s, pickup.steps(s, "```bash\nclaude 'hello'\n```")[0])
    return [("--remote-control" in c) for c in got]


assert all_ways() == [True] * 6, got
core.CFG["remote_control"] = False
assert all_ways() == [False] * 6, got
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
d = newsession.NewSessionDialog(w)
assert not d.remote.get_active(), "the wizard starts with your setting"
d.destroy()


def go():
    # a search that is still running when you switch it off brings nothing back
    slow = search.search
    search.search = lambda q: (time.sleep(0.8), {s["id"]: (1, "x")})[1]
    w.search.set_text("cookie")
    w._run_search()
    w.inside.set_active(False)
    w.on_search()
    GLib.timeout_add(1500, lambda: (done(slow), False)[1])


def done(slow):
    search.search = slow
    assert not w.hits, w.hits
    # another tool's chat rewritten at the same size is shown afresh
    w.inside.set_active(True)
    w.search.set_text("")
    p = H + "/copy.jsonl"
    line = lambda t: json.dumps({"type": "user", "timestamp": "2026-12-03T10:00:00Z", "message": {"content": t}}) + "\n"
    with open(p, "w") as fh:
        fh.write(line("first words"))
    a = dict(s, id="11111111-1111-4111-8111-111111111111", path=p, agent="codex", real="x", size=1)
    w.sessions.append(a)
    w.by_id[a["id"]] = a
    w.show_chat(a["id"])
    GLib.timeout_add(1500, lambda: (rewrite(a, p, line), False)[1])


def rewrite(a, p, line):
    c = w.chat
    opened = []
    real = c.open
    c.open = lambda x: (opened.append(1), real(x))[1]
    c.more()
    assert not opened, "nothing changed"
    with open(p, "w") as fh:
        fh.write(line("other words"))
    os.utime(p, (time.time() + 5, time.time() + 5))
    c.more()
    assert opened, "rewritten at the same size"
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, go)
GLib.timeout_add_seconds(40, lambda: os._exit(3))
Gtk.main()
