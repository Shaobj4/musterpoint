import os, sys, json, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
os.environ["WEBKIT_DISABLE_COMPOSITING_MODE"] = "1"
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import musterpoint.gui as g
from musterpoint import core, family as f, agents
from musterpoint.reader import render
from musterpoint.badges import badge
from gi.repository import Gtk, Gdk

live = {}
g.live_sessions = lambda *a, **k: dict(live)
core.live_sessions = g.live_sessions
mk = lambda st: {
    "status": st,
    "remote": False,
    "tmux": "",
    "name": "n",
    "pid": 1,
    "kind": "interactive",
    "cwd": "",
    "waitingFor": "",
    "bridge": "",
}
T = lambda n: {"role": "tool", "text": f"step {n}", "input": "in", "result": "out", "ts": ""}
M = lambda r, t: {"role": r, "text": t, "ts": ""}
p = render([M("user", "hi"), T(1), T(2), T(3), M("claude", "**yes** <script>x</script>"), T(4)])
assert (
    len(p) == 4
    and "<b>3</b> steps" in p[1]
    and "<b>1</b> step<" in p[3]
    and "<script>" not in "".join(p)
    and "<strong>yes" in p[2]
), p
assert len({badge(a).get_pixels() for a in ("claude", "codex", "opencode")}) == 3
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.resize(1280, 780)
w.show_all()
said = []
w.say = lambda t: said.append(t)


def js(code, cb):
    def fin(v, r, *_):
        try:
            x = v.evaluate_javascript_finish(r).to_string()
        except Exception as e:
            x = "ERR " + str(e)
        cb(x)

    w.chat.web.evaluate_javascript(code, -1, None, None, None, fin)


def use(n):
    return (
        json.dumps(
            {
                "type": "assistant",
                "timestamp": "2026-12-03T10:00:00Z",
                "message": {
                    "content": [
                        {"type": "tool_use", "id": f"t{n}", "name": "Bash", "input": {"command": f"do {n}"}}
                    ]
                },
            }
        )
        + "\n"
    )


say = (
    lambda t: json.dumps(
        {
            "type": "assistant",
            "timestamp": "2026-12-03T10:00:00Z",
            "message": {"content": [{"type": "text", "text": t}]},
        }
    )
    + "\n"
)


def go():
    # sorting by status
    ss = w.sessions
    ids = [s["id"] for s in ss]
    gone = ss[7]
    gone["cwd"] = H + "/nowhere"
    w._dirs = (0, {})
    live.update({ids[5]: mk("idle"), ids[6]: mk("busy"), ids[8]: mk("waiting")})
    w.live = dict(live)
    w.sort.set_sort_column_id(g.C_TITLE, Gtk.SortType.ASCENDING)
    w.sort.set_sort_column_id(g.C_STATUS, Gtk.SortType.ASCENDING)
    order = [r[g.C_ID] for r in w.sort]
    assert order[:3] == [ids[8], ids[6], ids[5]] and order[-1] == gone["id"], [
        w.by_id[i]["title"] for i in order
    ]
    mid = [w.by_id[i]["mtime"] for i in order[3:-1]]
    assert mid == sorted(mid, reverse=True), "newest first within closed"
    # badges
    assert not w.icon_col.get_visible()
    ss[1]["agent"] = "codex"
    ss[1]["real"] = "r"
    ss[2]["agent"] = "opencode"
    ss[2]["real"] = "q"
    w.loaded(ss)
    assert w.icon_col.get_visible() and len({r[g.C_ICON].get_pixels() for r in w.store}) == 3
    # family suggestions
    core.update_state(
        lambda st: st.__setitem__(
            "family",
            {
                "found": [[ids[3], ids[4], "names a file"], ["gone", "x", "y"], [ids[4], ids[9], "same"]],
                "links": {},
                "no": [],
            },
        )
    )
    assert len(f.waiting(w.sessions)) == 2
    w.view_key = "needs"
    w.render_needs()
    L = lambda x: [l.get_text() for l in find(x, Gtk.Label, [])]
    assert any("2 possible family links" in x for x in L(w.needs_box))
    w.render_needs()
    f.refuse(ids[4], ids[9])
    f.link(ids[3], ids[4])
    assert not f.waiting(w.sessions) and f._data()["found"], "answers keep the rest"
    w.render_needs()
    assert not any("family link" in x for x in L(w.needs_box))
    assert f.looked() == 0
    f.look([])
    assert f.looked() > 0 and f.parent(ids[3]) == ids[4], "a look keeps the links"
    w.view_key = "all"
    s = w.S = w.by_id[ids[5]]
    open(s["path"], "a").write(use(1) + use(2))
    w.show_chat(s["id"])
    GLib.timeout_add(2800, c1)


def find(x, t, o):
    if isinstance(x, t):
        o.append(x)
    if isinstance(x, Gtk.Container):
        x.forall(lambda k: find(k, t, o))
    return o


Q = "(function(){var l=document.getElementById('log'),s=l.querySelectorAll('details.steps'),z=s[s.length-1];return [s.length,z.querySelectorAll('details.tool').length,z.open,z.querySelector('summary').innerText,l.querySelectorAll('details.msg[open]').length,l.querySelectorAll('details.msg').length,getComputedStyle(z).display].join('|')})()"


def c1():
    assert not any(
        isinstance(k, Gtk.Box) and w.chat.steps in find(k, Gtk.ComboBoxText, [])
        for k in w.chat.get_children()[1:]
    ), "one bar only"
    js(Q, c2)


def c2(t):
    w.base = t.split("|")
    assert w.base[1] == "2" and w.base[2] == "false" and "2 steps" in w.base[3] and w.base[4] == w.base[5], t
    open(w.S["path"], "a").write(use(3) + say("after the steps") + use(4))
    GLib.timeout_add(
        4800,
        lambda: (
            js(
                "(function(){var s=document.querySelectorAll('#log details.steps');return [s.length,s[s.length-2].querySelectorAll('details.tool').length,s[s.length-2].querySelector('summary').innerText,s[s.length-1].querySelectorAll('details.tool').length].join('|')})()",
                c3,
            ),
            False,
        )[1],
    )


def c3(t):
    n, a, x, b = t.split("|")
    assert int(n) == int(w.base[0]) + 1 and a == "3" and "3 steps" in x and b == "1", t
    w.chat.fold_all(False)
    GLib.timeout_add(
        400,
        lambda: (
            js(
                "document.querySelectorAll('#log details.msg[open]').length+'|'+document.querySelector('#log details.msg .peek').offsetHeight",
                c4,
            ),
            False,
        )[1],
    )


def c4(t):
    n, h = t.split("|")
    assert n == "0" and int(h) > 0, t
    w.chat.fold_all(True)
    w.chat.steps.set_active_id("open")
    GLib.timeout_add(400, lambda: (js(Q, c5), False)[1])


def c5(t):
    assert t.split("|")[2] == "true" and json.load(open(g.UI))["chat_steps"] == "open", t
    open(w.S["path"], "a").write(use(5))
    GLib.timeout_add(4800, lambda: (js(Q, c6), False)[1])


def c6(t):
    assert t.split("|")[2] == "true" and t.split("|")[1] == "2", t
    w.chat.steps.set_active_id("hide")
    GLib.timeout_add(400, lambda: (js(Q, c7), False)[1])


def c7(t):
    assert t.split("|")[6] == "none", t
    w.chat.open(w.S)
    GLib.timeout_add(2500, lambda: (js(Q, c8), False)[1])


def c8(t):
    assert t.split("|")[6] == "none", "choice kept when reopened: " + t
    w.chat.steps.set_active_id("fold")
    GLib.timeout_add(700, shot)


def shot():
    win = w.get_window()
    G = lambda n: Gdk.pixbuf_get_from_window(win, 0, 0, win.get_width(), win.get_height()).savev(
        H + "/" + n + ".png", "png", [], []
    )
    G("chat")
    w.hide_chat()
    GLib.timeout_add(700, lambda: (G("list"), print("ALL PASSED"), os._exit(0)))


GLib.timeout_add(3000, go)
GLib.timeout_add_seconds(70, lambda: os._exit(3))
Gtk.main()
