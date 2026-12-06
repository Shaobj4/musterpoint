import os, sys, json, time, errno, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
os.environ["WEBKIT_DISABLE_COMPOSITING_MODE"] = "1"
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import switchboard.gui as g
from switchboard import core, agents as a, handover as h
from gi.repository import Gtk

live = {}
g.live_sessions = lambda *x, **k: dict(live)
core.live_sessions = g.live_sessions
# model names
for m, n in (
    ("claude-opus-5-5", "Opus 5.5"),
    ("claude-fable-5-2[1m]", "Fable 5.2"),
    ("claude-haiku-4-5-20251001", "Haiku 4.5"),
    ("claude-sonnet-5", "Sonnet 5"),
    ("gpt-5.6-codex", "gpt-5.6-codex"),
    ("a/b/some-model", "some-model"),
    ("", ""),
):
    assert core.short_model(m) == n, (m, core.short_model(m))
# 1 a cross-drive move whose clean-up fails is put back whole
s = core.all_sessions()[0]
side = s["path"][:-6]
os.makedirs(side + "/d")
[open(f"{side}/d/{i}", "w").write("x" * i) for i in range(5)]
N = H + "/np"
os.makedirs(N)
rn = os.rename
drop = core._drop
n = [0]


def xdev(x, y, *k, **w):
    if core.PART in str(x):
        return rn(x, y)
    raise OSError(errno.EXDEV, "other drive")


def bad(p):
    if p == side and not n[0]:
        n[0] = 1
        os.unlink(side + "/d/1")
        raise OSError(errno.EACCES, "denied")
    return drop(p)


os.rename = xdev
core._drop = bad
ok, m = core.rehome(s, N, {})
os.rename, core._drop = rn, drop
assert (
    not ok
    and "everything was put back" in m
    and sorted(os.listdir(side + "/d")) == list("01234")
    and os.path.exists(s["path"])
), (ok, m)
new = os.path.join(core.PROJECTS, core.folder_key(N))
assert not [f for f in os.listdir(new)] if os.path.isdir(new) else True
# 3 late results
k = set()
U = json.dumps(
    {
        "type": "assistant",
        "message": {
            "content": [{"type": "tool_use", "id": "t9", "name": "Bash", "input": {"command": "slow"}}]
        },
    }
).encode()
R = json.dumps(
    {
        "type": "user",
        "message": {"content": [{"type": "tool_result", "tool_use_id": "t9", "content": "late <b>result"}]},
    }
).encode()
e = core.entries([U], k)
assert k == {"t9"} and e[0]["id"] == "t9"
e = core.entries([R], k)
assert e == [{"role": "result", "id": "t9", "ts": "", "text": "late <b>result"}]
assert core.entries([R], set()) == [] and core.entries([R]) == []
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.resize(1280, 780)
w.show_all()
said = []
w.say = lambda t: said.append(t)


def find(x, t, o):
    if isinstance(x, t):
        o.append(x)
    if isinstance(x, Gtk.MenuButton) and x.get_popover():
        find(x.get_popover(), t, o)
    if isinstance(x, Gtk.Container):
        x.forall(lambda c: find(c, t, o))
    return o


def go():
    # 2 sidebar settings survive tools appearing
    w.set_layout("sidebar")
    ss = w.sessions
    ss[1].update(agent="codex", real="r")
    a.program = lambda n: "" if n == "codex" else "/x/" + n
    w.loaded(ss)
    got = find(w.side_tools, Gtk.CheckButton, [])
    assert set(w.toggles) <= set(got), (len(got), len(w.toggles))
    assert any("very short" in t.get_label() for t in w.toggles) and not any(
        "test" in t.get_label() for t in w.toggles
    )
    w.set_layout("clean")
    b = [
        x
        for x in find(w.header, Gtk.RadioButton, [])
        if "Codex" in [l.get_text() for l in find(x, Gtk.Label, [])]
    ][0]
    assert "isn't installed" in b.get_tooltip_text()
    # icon only under All; model column
    assert w.icon_col.get_visible()
    w.set_agent("claude")
    assert not w.icon_col.get_visible()
    w.set_agent("all")
    assert w.icon_col.get_visible()
    s = ss[0]
    open(s["path"], "a").write(
        json.dumps({"type": "assistant", "message": {"model": "claude-opus-5-5", "content": []}}) + "\n"
    )
    w.grown({x["id"]: x for x in core.all_sessions()})
    row = [r for r in w.store if r[g.C_ID] == s["id"]][0]
    assert "Opus 5.5" in row[g.C_SIZE] and w.size_col.get_title() == "Model · size", row[g.C_SIZE]
    w.set_density("compact")
    row = [r for r in w.store if r[g.C_ID] == s["id"]][0]
    assert "Opus" not in row[g.C_SIZE] and w.size_col.get_title() == "Size"
    w.set_density("comfortable")
    assert "Opus 5.5" in [r for r in w.store if r[g.C_ID] == s["id"]][0][g.C_SIZE]
    # the handover window: all in one, and from a file
    w.go_to(s["id"])
    asked = []
    h.start = lambda s, **k: (asked.append(s["id"]), (True, "ok", H + "/ho.md"))[1]
    GLib.timeout_add(700, drive, "one")
    w.on_handover()
    GLib.timeout_add(900, two, s)


def dlg():
    return [
        x
        for x in Gtk.Window.list_toplevels()
        if x.get_title() == "Hand over and continue" and x.get_visible()
    ][0]


def drive(kind):
    d = dlg()
    r = find(d, Gtk.RadioButton, [])
    tv = find(d, Gtk.TextView, [])[0]
    tv.get_buffer().set_text("start with the tests\x1b[A")
    go_ = d.get_widget_for_response(Gtk.ResponseType.OK)
    if kind == "one":
        assert r[0].get_active() and go_.get_sensitive()
        d.response(Gtk.ResponseType.OK)
    elif kind == "nofile":
        fresh = [x for x in r if "saved conversation" in x.get_label()][0]
        fresh.set_active(True)
        assert go_.get_sensitive(), "the fresh-session way needs no file"
        [x for x in r if "file I already have" in x.get_label()][0].set_active(True)
        assert not go_.get_sensitive()
        d.response(Gtk.ResponseType.CANCEL)


def two(s):
    x = core.load_state()["handovers"][s["id"]]
    assert x["check"] is True and x["notes"] == "start with the tests [A", "\x1b" not in x["notes"]
    core.update_state(lambda st: st["handovers"].clear())
    GLib.timeout_add(700, drive, "nofile")
    w.on_handover()
    assert not core.load_state()["handovers"]
    f = H + "/own.md"
    open(f, "w").write("word " * 60)
    got = []
    h.core.start_session = lambda o: (got.append(o), (True, "ok"))[1]
    w.ask_handover = lambda *a: {"file": f, "check": True, "notes": "be quick"}
    w.on_handover()
    assert got and f in got[0]["message"] and got[0]["message"].endswith("My own note for you: be quick"), got
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(3000, go)
GLib.timeout_add_seconds(50, lambda: os._exit(3))
Gtk.main()
