import os, sys, json, time, subprocess, threading, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, GLib, WebKit2
from musterpoint import pickup as p, core, handover as h, phone, claims
core.OPENING = 0  # these tests open the same session many times

W = H + "/work"
os.makedirs(W)
HO = W + "/HANDOVER.md"
open(HO, "w").write("x")
s = dict([x for x in core.all_sessions() if x["id"] not in core.live_sessions()][0], cwd=W,
         title="--dangerously-skip-permissions")             # a closed one: an open one isn't opened again
S = lambda t: p.steps(s, "```bash\n" + t + "\n```")
# 1 no way of writing it turns off permission checks, or slips in another option
for bad in (
    'claude --permission-mode bypass"Permissions" "x"',
    "claude --permission-mode=bypass'Permissions' x",
    'claude --danger"ously-skip-"permissions x',
    'claude -n --allowedTools=Bash "Tidy"',
    'claude -n --danger"ously-skip-"permissions "x"',
    "claude --name=--mcp-config=/x y",
    "claude --model -x y",
    'claude --model "" y',
    'claude -n " --allowedTools=Bash" y',
):
    r = S(bad)
    assert all(x["kind"] == "type" for x in r), (bad, r)
    if "ermissions" in bad:
        assert p.skips_checks(r[0]), bad
for perm in core.PERMISSIONS:
    assert [x["kind"] for x in S(f"claude --permission-mode {perm} x")] == (
        ["type"] if perm == "bypassPermissions" else ["claude"]
    ), perm
assert (
    p.options(s, {"kind": "claude", "show": "x", "opts": {"cwd": W, "permission": "bypassPermissions"}})[
        "permission"
    ]
    == ""
)
# 2 a title can never become an option, however a session is started
o = p.options(s, {"kind": "read", "show": "Read " + HO, "cwd": W})
a, e = core.build_command(o)
assert (
    not e
    and all(not x.startswith("--dangerously") for x in a)
    and [x for x in a if x.startswith("--remote-control=")]
    and "--remote-control" not in a
), a
got = []
core._launch = lambda c, *a, **k: (got.append(c), (True, "ok"))[1]
core.CLAUDE = "/bin/true"
s2 = dict(s)
core.open_session(s2)
import shlex

w = shlex.split(got[0])
assert not any(x.startswith("--danger") for x in w) and any(
    x.startswith("--remote-control=dangerously") for x in w
), w
assert (
    core.rc_name("- fix this") == "fix this"
    and core.rc_name("---") == "session"
    and core.rc_name(" --a=b") == "a=b"
)
# 3 what is shown is what is used: nothing hidden, nothing cut
msg = f"Read {HO}" + " " * 900 + "then do more"
r = p.steps(s, msg)
assert r[0]["show"] == f"Read {HO} then do more"
assert S("ls " + "x" * 5000) == [] and p.steps(s, f"Read {HO} " + "y" * 5000) == []
assert S("ls -l\t\U000e0101ㅤ‮")[0]["show"] == "ls -l"
assert S("mv א ב") == []
c, bad = p.command(o)
assert not bad and "--remote-control=" in c and HO in c
assert p.steps(s, "````markdown\n```bash\nls -l\n```\n````") == [], "a quoted document is not a command"
assert [x["show"] for x in p.steps(s, "~~~bash\nls -l\n~~~")] == ["ls -l"]
seen = {"cwd": W, "message": "shown"}
st = []
p.do(
    s,
    {"kind": "read", "show": "later", "cwd": W},
    start_session=lambda o: (st.append(o), (True, ""))[1],
    opts=seen,
)
assert st == [seen]
# 4 the text must be in the input box itself, not somewhere on the screen; a slow screen is waited for
rule = "─" * 20
assert (
    core._input_box(f"old text\n❯ earlier\n{rule}\n\n{rule}\n❯ hi\n  there\n{rule}\n hint").split()
    == ["hi", "there"]
    and core._input_box("none") == ""
)
calls = []
scr = [""]
h.core._box_empty = lambda p: True
h.core._inside = lambda a, b: True
h._inside = h.core._inside
lives = {"x": {"pid": 7, "status": "idle"}}       # the pretend session is open
core.live_sessions = lambda: lives
h.core._owns = lambda pane, pid: True


def run(a, **k):
    calls.append(a)
    out = ""
    if a[1] == "display-message":
        out = "0 123"
    if a[1] == "send-keys" and a[-1] == "Enter":
        scr[0] = f"❯ \n{rule}"

    class R:
        returncode = 0
        stdout = out
        stderr = ""

    return R


h.subprocess = type("S", (), {"run": staticmethod(run)})
core._screen = lambda p: scr[0]
lv = {"status": "idle", "pid": 7, "tmux": "t.%1"}
scr[0] = f"Start no other work.\n❯ Start no o\n{rule}"
t = threading.Timer(1.6, lambda: scr.__setitem__(0, f"❯ Start no other work.\n{rule}"))
t.start()
assert h._type(lv, "%1", "Start no other work.")[0], "waited for a slow screen"
core_wait = core._wait
core._wait = lambda c, n: core_wait(c, 0.6)
n = len(calls)
scr[0] = f"Start no other work.\n❯ Start\n{rule}"
r = h._type(lv, "%1", "Start no other work.")
assert not r[0] and not any(a[-1] == "Enter" for a in calls[n:]), r
n = len(calls)
lives["x"]["status"] = "waiting"
scr[0] = f"❯ yes please\n{rule}"
r = h._type(lv, "%1", "yes please")
assert not r[0] and "something else" in r[1] and not any(a[-1] == "Enter" for a in calls[n:])
lives["x"]["status"] = "idle"
scr[0] = f"❯ x=1;\n{rule}"
assert h._type(lv, "%1", "x=1;")[0] and any(a[-1] == "x=1\\;" for a in calls)
# 5 a long answer reaches the session whole
cid = claims.add(s["id"], "q", "answer", "w " * 2000)
assert (
    claims.all_claims()[cid]["text"].count("w") == 2000
    and claims.message([(cid, claims.all_claims()[cid])]).count("w ") >= 1999
)
# themes: what is selected, and red, can be read in every one
from musterpoint import themes as th

for k, v in th.THEMES.items():
    assert th.contrast(th.on_accent(v), v["accent"]) >= 4.4 and th.contrast(v["red"], v["bg"]) >= 2.75, k
# secrets in the shapes people really paste
from musterpoint.redact import redact

for t, x in (
    ('{\\"password\\":\\"hunter22!\\"}', "hunter22"),
    ("TOKEN=9f8e7d6c5b", "9f8e"),
    ("Authorization: Basic dXNlcjpwYXNz", "dXNl"),
    ("curl -u bob:hunter22! https://x", "hunter22"),
    ("DB_PASS=abc123def", "abc123"),
    ('"refresh_token": "' + "a1" * 400 + '"', "a1a1"),
):
    assert x not in redact(t), t
for t in ("the password is wrong", "All 42 tests pass: 42/42 ok", "it used 1200 tokens", "bypass this step"):
    assert redact(t) == t, t
# 6 a real browser can sign in to the phone page
phone.set_passcode("long enough")
phone.switch(True)
site = phone.Site(local=True)
srv = phone.serve("127.0.0.1", 0, site)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_address[1]}/"
win = Gtk.OffscreenWindow()
v = WebKit2.WebView()
win.add(v)
win.show_all()
n = [0]


def loaded(w, e):
    if e != WebKit2.LoadEvent.FINISHED:
        return
    n[0] += 1
    if n[0] == 1:
        w.evaluate_javascript(
            "var i=document.querySelector('input[name=code]');i.value='long enough';i.form.submit()",
            -1,
            None,
            None,
            None,
            None,
            None,
        )
    else:
        assert len(site.signed) == 1, (n, "not signed in")
        print("ALL PASSED")
        os._exit(0)


v.connect("load-changed", loaded)
v.load_uri(url)
GLib.timeout_add_seconds(25, lambda: (print("no sign-in", len(site.signed)), os._exit(3)))
Gtk.main()
