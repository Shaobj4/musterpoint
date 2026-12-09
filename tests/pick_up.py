import os, sys, json, time, subprocess, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from gi.repository import GLib
import musterpoint.gui as g
from musterpoint import pickup as p, core, handover as h
from gi.repository import Gtk, Gdk

live = {}
g.live_sessions = lambda *a, **k: dict(live)
core.live_sessions = g.live_sessions
W = H + "/work"
os.makedirs(W)
HO = W + "/HANDOVER-1.md"
open(HO, "w").write("x")
open(W + "/go.sh", "w").write("echo hi\n")
s = dict(core.all_sessions()[0], cwd=W)
S = lambda t: p.steps(s, t)
kinds = lambda t: [(x["kind"], x["show"]) for x in S(t)]
# --- what is recognised
assert kinds(f"Done.\n\n- Read {HO} and carry on.\n") == [("read", f"Read {HO} and carry on.")]
assert (
    kinds(f"Paste this:\n```\nRead {HO} first. Then wait.\n```") == [("read", f"Read {HO} first. Then wait.")]
    and kinds("Read /no/such/file.md") == []
)
o = S(f'```bash\ncd {W} && claude --model opus --effort=high -n "My job" \'Read it; then "go" $HOME\'\n```')[
    0
]
assert o["kind"] == "claude" and o["opts"] == {
    "cwd": W,
    "remote": True,
    "model": "opus",
    "effort": "high",
    "name": "My job",
    "message": 'Read it; then "go" $HOME',
}, o
assert S("```\nclaude\n```")[0]["opts"] == {"cwd": W, "remote": True}
assert kinds(f"```bash\ncd {W} && ./go.sh\n```") == [("type", f"cd {W} && ./go.sh")] and kinds(
    "```\n$ ls -l\n```"
) == [("type", "ls -l")]
# --- a claude line Musterpoint can't fully honour is only ever typed, never started
for bad in (
    "claude 'hi'; rm -rf x",
    'claude "$(id)"',
    'claude "`id`"',
    "claude --dangerously-skip-permissions 'x'",
    "claude --permission-mode bypassPermissions x",
    "claude --mcp-config x y",
    "claude a b",
    "claude 'x' > out",
    "claude x | sh",
    "claude x &",
    "claude --effort silly x",
    "claude --settings '{}' x",
):
    r = S(f"```bash\n{bad}\n```")
    assert [x["kind"] for x in r] == ["type"] and r[0]["show"] == bad, (bad, r)
assert p.skips_checks(S("```bash\nclaude --dangerously-skip-permissions 'x'\n```")[0])
# --- what is not
for no in (
    "Claude is great and claude can help",
    "```python\nprint(1)\n```",
    "```bash\n/rename thing\n```",
    "```bash\nask the list to be read\n```",
    "```bash\nclaude --resume …\n```",
    "Just text",
    "",
    "```bash\nls <your folder>\n```",
    "```bash\n# ls\n```",
):
    assert [k for k in kinds(no) if no.find("resume") < 0] == [], (no, kinds(no))
assert "\x1b" not in S("```bash\nls \x1b[31m-l\n```")[0]["show"]
assert len(S("```bash\n" + "\n".join(f"ls {n}" for n in range(6)) + "\n```")) <= 6
# --- only Claude's words since you last spoke, never a helper's
L = lambda **k: json.dumps(k) + "\n"
A = lambda t, **k: L(
    type="assistant",
    timestamp="2026-12-03T12:00:00Z",
    message={"content": [{"type": "text", "text": t}]},
    **k,
)
open(s["path"], "a").write(
    A(f"Read {HO}")
    + L(type="user", message={"content": "no, not that"})
    + A("```bash\nls side\n```", isSidechain=True)
    + A("Fine.")
)
assert p.steps(s) == []
open(s["path"], "a").write(A(f"Next:\n```bash\ncd {W} && ./go.sh\n```"))
assert [x["show"] for x in p.steps(s)] == [f"cd {W} && ./go.sh"]
assert p.last_message(H + "/none") == ""
# --- doing it
got = []
st = S(f"Read {HO}")[0]
r = p.do(s, st, start_session=lambda o: (got.append(o), (True, "ok"))[1])
assert (
    r[0] and got[0]["message"] == f"Read {HO}" and got[0]["cwd"] == W and got[0]["name"].endswith("(part 2)")
)
assert core.build_command(dict(got[0]))[1] == ""
ran = W + "/ran"
cmd = f"touch {ran}; echo 'it ran'"
lau = []
r = p.do(
    s,
    {"kind": "type", "show": cmd, "cwd": W},
    launch=lambda c, t, d, tag: (lau.append((c, d)), (True, "opened"))[1],
)
assert r[0] and "not run" in r[1] and lau[0][1] == W
assert not p.do(s, {"kind": "type", "show": "ls", "cwd": "/no/where"})[0]
T = lambda *a: subprocess.run(["tmux", "-L", "sbtest58", *a], capture_output=True, text=True).stdout
try:
    T("-f", "/dev/null", "new-session", "-d", "-s", "t", "-x", "150", "-y", "20", "-c", W, lau[0][0])
    time.sleep(2)
    sc = T("capture-pane", "-p", "-t", "t")
    assert cmd in sc and "Nothing has run yet" in sc and not os.path.exists(ran), sc
    T("send-keys", "-t", "t", "Enter")
    time.sleep(1.5)
    assert os.path.exists(ran), T("capture-pane", "-p", "-t", "t")
    T("kill-session", "-t", "t")
    os.unlink(ran)
    T("-f", "/dev/null", "new-session", "-d", "-s", "t", "-x", "150", "-y", "20", "-c", W, lau[0][0])
    time.sleep(2)
    T("send-keys", "-t", "t", "C-c")
    time.sleep(1)
    T("send-keys", "-t", "t", "Enter")
    time.sleep(1)
    assert not os.path.exists(ran), T("capture-pane", "-p", "-t", "t")
finally:
    T("kill-server")
# --- the window
calls = []
ans = [Gtk.ResponseType.CANCEL]
DO = p.do
p.do = lambda s, st, **k: (calls.append(st["show"]), (True, "opened"))[1]
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.resize(1280, 780)
w.show_all()


def shot(win, n):
    x = win.get_window()
    Gdk.pixbuf_get_from_window(x, 0, 0, x.get_width(), x.get_height()).savev(H + "/" + n, "png", [], [])


def answer(n, r):
    def f():
        d = [x for x in Gtk.Window.list_toplevels() if isinstance(x, Gtk.Dialog) and x.get_visible()]
        shot(d[0], n)
        d[0].response(r)
        return False

    GLib.timeout_add(900, f)


def a():
    w.by_id[s["id"]]["cwd"] = W
    w.go_to(s["id"])
    answer("pick.png", Gtk.ResponseType.CANCEL)
    w.on_pickup()
    assert calls == [], "Cancel starts nothing"
    answer("pick2.png", Gtk.ResponseType.OK)
    w.on_pickup()
    assert (
        calls == [f"cd {W} && ./go.sh"]
        and "Press Enter there" in w.hand_done[-1][1]
        and w.hand_box.get_visible()
    )
    other = [x for x in w.sessions if x["id"] != s["id"] and not p.steps(x)][0]
    answer("pick3.png", Gtk.ResponseType.OK)
    w.on_pickup(other["id"])
    assert len(calls) == 1
    m = w.context_menu()
    assert any("Pick up" in (i.get_label() or "") for i in m.get_children())
    w.show_chat(s["id"])
    GLib.timeout_add(2500, b)


def b():
    c = w.chat
    assert c.next_btn.get_visible()
    shot(w, "chat.png")
    live[s["id"]] = {
        "status": "busy",
        "remote": False,
        "tmux": "",
        "name": "n",
        "pid": 1,
        "kind": "interactive",
        "cwd": "",
        "waitingFor": "",
        "bridge": "",
        "since": 0,
    }
    w.live = dict(live)
    c.poll()
    assert not c.next_btn.get_visible(), "not while it works"
    live.clear()
    w.live = {}
    open(s["path"], "a").write(L(type="user", message={"content": "thanks"}))
    c.poll()
    GLib.timeout_add(1500, e)


def e():
    assert not w.chat.next_btn.get_visible()
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(2500, a)
GLib.timeout_add_seconds(60, lambda: os._exit(3))
Gtk.main()
