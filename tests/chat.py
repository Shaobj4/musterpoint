import os, sys, json, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
os.environ["WEBKIT_DISABLE_COMPOSITING_MODE"] = "1"
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import switchboard.gui as g
from switchboard import core, handover as h, agents
from gi.repository import Gtk, Gdk

live = {}
g.live_sessions = lambda *a, **k: dict(live)
core.live_sessions = g.live_sessions
agents.available = lambda: ["claude", "codex", "opencode"]
agents.program = lambda n: "/x/" + n
typed = []
answer = [(True, "asked")]
h.type_into = lambda lv, t: (typed.append(t), answer[0])[1]
raised = []
g.focus_session = lambda s, lv: (raised.append(s["title"]), (True, ""))[1]
mk = lambda st, kind="interactive": {
    "status": st,
    "remote": False,
    "tmux": "t.%1",
    "name": "n",
    "pid": 1,
    "kind": kind,
    "cwd": "",
    "waitingFor": "",
}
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


def line(role, text):
    return (
        json.dumps(
            {
                "type": role,
                "timestamp": "2026-12-03T10:00:00Z",
                "message": {
                    "role": role,
                    "content": text if role == "user" else [{"type": "text", "text": text}],
                },
            }
        )
        + "\n"
    )


def go():
    s = w.S = w.sessions[0]
    w.O = w.sessions[1]
    live[s["id"]] = mk("idle")
    live[w.O["id"]] = mk("idle")
    w.live = dict(live)
    p = [r.path for r in w.sort if r[g.C_ID] == s["id"]][0]
    w.on_double_click(w.view, p, None)
    assert w.pages.get_visible_child_name() == "chat" and not raised
    GLib.timeout_add(2500, shown)


def shown():
    js("document.getElementById('log').innerText", s1)


def s1(t):
    assert "redirect" in t, t[:200]
    w._nav_sig = None
    w.rebuild_nav()
    w.tick()
    assert w.pages.get_visible_child_name() == "chat", "refresh keeps the chat"
    w.H0 = None
    w.chat.text.get_buffer().set_text("half typed")
    open(w.S["path"], "a").write(
        line(
            "assistant",
            "NEWLINE one <script>window.BAD=1</script> <img src=x onerror='window.BAD=2'> [x](javascript:alert(1)) **bold**",
        )
        + line("user", "from phone <b>raw</b>")
        + '{"type":"assistant","half'
    )
    GLib.timeout_add(
        4500,
        lambda: (
            js(
                "document.getElementById('log').innerText+'||'+window.BAD+'||'+document.querySelectorAll('#log img,#log script').length+'||'+[...document.querySelectorAll('#log a')].map(a=>a.getAttribute('href')).join()+'||'+document.querySelectorAll('#log strong').length",
                s2,
            ),
            False,
        )[1],
    )


def s2(t):
    body, bad, n, hrefs, strong = t.rsplit("||", 4)
    assert (
        "NEWLINE one" in body
        and "from phone <b>raw</b>" in body
        and bad == "undefined"
        and n == "0"
        and "javascript" not in hrefs
        and int(strong) >= 1
    ), (body[-200:], bad, n, hrefs, strong)
    assert w.chat.get_text() == "half typed", "typing kept while it updates"
    assert body.count("NEWLINE one") == 1
    e = Gdk.Event.new(Gdk.EventType.KEY_PRESS)

    class E:
        keyval = Gdk.KEY_Return
        state = Gdk.ModifierType(0)

    class F:
        keyval = Gdk.KEY_Return
        state = Gdk.ModifierType.SHIFT_MASK

    assert w.chat.on_key(None, F) is False
    answer[0] = (False, "it is busy working")
    assert w.chat.on_key(None, E) is True
    GLib.timeout_add(900, s3)


def s3():
    assert (
        typed == ["half typed"]
        and w.chat.get_text() == "half typed"
        and "still here" in w.chat.note.get_text()
    )
    answer[0] = (True, "asked")
    w.chat.send()
    w.chat.send()
    GLib.timeout_add(900, s4)


def s4():
    assert len(typed) == 2 and w.chat.get_text() == "" and w.chat.note.get_text() == "Sent."
    w.chat.text.get_buffer().set_text("for A")
    w.show_chat(w.O["id"])
    assert w.chat.get_text() == ""
    w.chat.text.get_buffer().set_text("for B")
    w.show_chat(w.S["id"])
    assert w.chat.get_text() == "for A", "each session keeps its own words"
    live[w.S["id"]]["status"] = "waiting"
    w.live = dict(live)
    w.chat.poll()
    assert "press Terminal" in w.chat.note.get_text() and "needs you" in w.chat.state.get_text()
    live.pop(w.S["id"])
    w.live = dict(live)
    w.chat.poll()
    assert not w.chat.row.get_sensitive() and "closed" in w.chat.state.get_text()
    c = dict(w.S, agent="codex", real="r")
    w.by_id[c["id"]] = c
    w.live = {c["id"]: mk("idle", "agent")}
    w.chat.open(c)
    assert not w.chat.row.get_sensitive() and "Codex" in w.chat.note.get_text()
    w.by_id[c["id"]] = w.S
    w.live = dict(live)
    w.hide_chat()
    assert w.pages.get_visible_child_name() == "list"
    live[w.S["id"]] = mk("idle")
    w.live = dict(live)
    w.open_chat.set_active(False)
    w.show_open(w.S["id"])
    assert raised and w.pages.get_visible_child_name() == "list"
    w.open_chat.set_active(True)
    open(w.S["path"], "w").write(line("user", "rewritten short"))
    w.show_chat(w.S["id"])
    GLib.timeout_add(1500, lambda: (js("document.getElementById('log').innerText", s5), False)[1])


def s5(t):
    assert "rewritten short" in t
    w.chat.poll()
    w.hide_chat()
    # the tool switch
    for a, n in (("codex", 1), ("opencode", 2)):
        x = w.sessions[n + 2]
        x["agent"] = a
        x["real"] = "r%d" % n
    w.agents_changed()
    assert w.agents_here == ["claude", "codex", "opencode"]
    for k, n in (("codex", 1), ("opencode", 1), ("claude", 8), ("all", 10)):
        w.set_agent(k)
        assert len(w.sort) == n and int(dict((a, c) for a, _l, c, _h in w.nav_rows())["all"]) == n, (
            k,
            len(w.sort),
        )
    assert w.icon_col.get_visible()
    for lay in ("icons", "sidebar", "clean"):
        w.set_layout(lay)
    sel = w.view.get_selection()
    sel.unselect_all()
    for r in w.sort:
        if r[g.C_ID] == w.sessions[3]["id"]:
            sel.select_iter(r.iter)
    m = w.context_menu()
    L = {i.get_label(): i.get_sensitive() for i in m.get_children() if i.get_label()}
    assert sum("Claude sessions only" in k and not v for k, v in L.items()) >= 6, L
    assert not w.act["bin"].get_sensitive()
    # new session with another tool
    from switchboard.newsession import NewSessionDialog

    d = NewSessionDialog(w, folder=H)
    d.set_accept_focus(False)
    d.tool.set_active_id("codex")
    d.message.get_buffer().set_text("hello; rm -rf ~")
    o = d.collect()
    a, p = core.build_command(o)
    assert a == ["/x/codex", "--", "hello; rm -rf ~"], (a, p)
    d.fill_review()
    assert "Codex" in d.summary.get_text() and "Permissions" not in d.summary.get_text()
    d.tool.set_active_id("opencode")
    a, p = core.build_command(d.collect())
    assert a is None and "first message" in p
    d.message.get_buffer().set_text("")
    assert core.build_command(d.collect())[0] == ["/x/opencode"]
    d.tool.set_active_id("claude")
    assert core.build_command(d.collect())[0][0] == core.CLAUDE
    assert core.build_command({"cwd": H, "tool": "evil"})[0] is None
    d.destroy()
    w.set_agent("all")
    w.show_chat(w.O["id"])
    assert w.selected_ids() == [w.O["id"]]
    GLib.timeout_add(1800, fin)


def fin():
    win = w.get_window()
    Gdk.pixbuf_get_from_window(win, 0, 0, win.get_width(), win.get_height()).savev(
        H + "/chat.png", "png", [], []
    )
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(3000, go)
GLib.timeout_add_seconds(60, lambda: os._exit(3))
Gtk.main()
