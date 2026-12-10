"""Answer a session's permission question from Musterpoint (10 Dec, Paul: "ask the question for me to
accept, deny"). A pretend Claude in a private tmux shows the real question layout and records the key."""
import json, os, subprocess, sys, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
from musterpoint import core, prompts

SOCK = "sbperm-test"
real = subprocess.run


def run(a, *k, **w):                                  # every tmux call goes to a PRIVATE server
    if a and a[0] == "tmux":
        a = ["tmux", "-L", SOCK] + list(a[1:])
    return real(a, *k, **w)


subprocess.run = run
real(["tmux", "-L", SOCK, "kill-server"], capture_output=True)
SCREEN = """● Creating a file
  ⎿  $ touch /tmp/demo/made-this

──────────────────────────────────────────────────────────────
 Bash command
 Create the made-this file in the demo folder

╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌
 touch /tmp/demo/made-this
╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌

 Do you want to proceed?
 ❯ 1. Yes
   2. Yes, and always allow access to /tmp/demo from this project
   3. Yes, and switch to auto mode · auto mode handles these prompts for you
   4. No

 tab to amend · ctrl+x r to report unwanted prompt · esc to cancel"""
p = prompts.parse(SCREEN)
assert p["kind"] == "Bash command" and p["detail"] == "touch /tmp/demo/made-this" and p["at_bottom"], p
assert p["title"] == "Create the made-this file in the demo folder" and p["choices"][0] == (1, "Yes"), p
assert prompts.parse("❯ hello\n" + "─" * 30) is None
assert not prompts.parse(SCREEN + "\nsomething printed after it\nand more")["at_bottom"], "must be Claude's own bottom"

# Claude hands the step to Musterpoint's permission hook just before it asks; the screen must show that step
SID = "11111111-2222-3333-4444-555555555555"
conv = ""
HOOK = os.path.join(os.environ["SB_CODE"], "bin", "musterpoint-permission-hook")


def record(cmd, tool="Bash", inp=None):
    real([sys.executable, HOOK], input=json.dumps({"session_id": SID, "tool_name": tool, "hook_event_name":
         "PermissionRequest", "tool_input": inp or {"command": cmd, "description": "x"}}), text=True,
         env=dict(os.environ, HOME=H), check=True)


def forget_all():
    try:
        os.remove(os.path.join(prompts.PERMS, SID + ".json"))
    except OSError:
        pass


state = {}
core.live_sessions = lambda: {k: dict(v) for k, v in state.items()}
record("touch /tmp/demo/made-this")
assert not prompts.pending(SID), "switched off: the hook notes nothing"
core._private_dir(core.STATE)
open(os.path.join(core.STATE, "permissions.on"), "w").close()      # (Settings > Answer permission questions)
record("touch /tmp/demo/made-this")
assert [x["input"]["command"] for x in prompts.pending(SID)][-1] == "touch /tmp/demo/made-this"
assert oct(os.stat(prompts.PERMS).st_mode & 0o777) == "0o700"
big = "x" * 2_100_000
record(big)                                           # too big: noted only as "a question came, unusable"
assert prompts.pending(SID)[-1]["name"] == "(too big)" and prompts.pending(SID)[-1]["input"] == {}

rec = os.path.join(H, "got.txt")
fake = os.path.join(H, "fakeclaude.py")


def write_fake(screen):
    open(fake, "w").write(
        "import sys, termios, tty, os\nprint(%r, flush=True)\nfd = sys.stdin.fileno()\nold = termios.tcgetattr(fd)\n"
        "tty.setraw(fd)\nc = os.read(fd, 1)\ntermios.tcsetattr(fd, termios.TCSADRAIN, old)\n"
        "open(%r, 'w').write('allowed' if c == b'1' else 'denied' if c == b'\\x1b' else repr(c))\n"
        "print('\\033[2J\\033[H❯ ', flush=True)\nimport time; time.sleep(30)\n" % (screen, rec))


def start(screen=SCREEN):
    """A pretend Claude showing the question; it marked itself waiting just now (after the hook ran)."""
    write_fake(screen)
    if os.path.exists(rec):
        os.remove(rec)
    real(["tmux", "-L", SOCK, "kill-session", "-t", "t"], capture_output=True)
    run(["tmux", "-f", "/dev/null", "new-session", "-d", "-s", "t", "-x", "120", "-y", "40", sys.executable, fake])
    time.sleep(1.2)
    out = real(["tmux", "-L", SOCK, "list-panes", "-t", "t", "-F", "#{pane_id} #{pane_pid}"], capture_output=True,
               text=True).stdout.split()
    lv = {"pid": int(out[1]), "tmux": "t." + out[0], "status": "waiting", "waitingFor": "permission prompt",
          "kind": "interactive", "since": time.time() * 1000}
    state.clear()
    state[SID] = dict(lv)
    return lv


def ask(cmd, screen=SCREEN, **k):
    forget_all()
    record(cmd, **k)
    return start(screen)


lv = ask("touch /tmp/demo/made-this")
r = prompts.read(SID, lv, conv)
assert r and r["can_allow"] and r["text"] == "touch /tmp/demo/made-this", r
# never another session, never a question you didn't see, never when it isn't waiting
assert prompts.answer("99999999-2222-3333-4444-555555555555", lv, conv, True, r["seen"])[0] is False
assert prompts.answer(SID, lv, conv, True, "x:y")[0] is False and not os.path.exists(rec)
state[SID]["status"] = "busy"
assert prompts.answer(SID, lv, conv, True, r["seen"])[0] is False and not os.path.exists(rec)
state[SID]["status"] = "waiting"
ok, msg = prompts.answer(SID, lv, conv, True, r["seen"])
time.sleep(0.4)
assert ok and open(rec).read() == "allowed", (ok, msg)
assert not prompts.pending(SID), "an answered step is forgotten"

# the screen says one thing, Claude's record another: no Allow, but saying no works
lv = ask("rm -rf /tmp/demo/everything")
r = prompts.read(SID, lv, conv)
assert r and not r["can_allow"] and "word for word" in r["why_not"], r
assert r["text"] == "rm -rf /tmp/demo/everything", "you see what Claude really asked"
assert prompts.answer(SID, lv, conv, True, r["seen"])[0] is False and not os.path.exists(rec)
ok, msg = prompts.answer(SID, lv, conv, False, r["seen"])
time.sleep(0.4)
assert ok and open(rec).read() == "denied", (ok, msg)

# an old record never stands in for the current question; two at once are refused
forget_all()
record("touch /tmp/demo/made-this")
time.sleep(0.1)
lv = start()
state[SID]["since"] = lv["since"] = (time.time() + 60) * 1000          # it started waiting a minute later
r = prompts.read(SID, lv, conv)
assert r and not r["can_allow"] and "exactly one step" in r["why_not"], r
forget_all()
record("touch /tmp/demo/made-this")
record("touch /tmp/demo/made-this")
lv = start()
r = prompts.read(SID, lv, conv)
assert r and not r["can_allow"] and "exactly one step" in r["why_not"], r

# a first choice that changes settings is never pressed from here
lv = ask("touch /tmp/demo/made-this", SCREEN.replace("❯ 1. Yes\n", "❯ 1. Yes, and always allow access to /tmp/demo from this project\n"))
r = prompts.read(SID, lv, conv)
assert r and not r["can_allow"] and "not a plain Yes" in r["why_not"], r

# spacing the screen can't show faithfully: no Allow
lv = ask("echo 'a  b'", SCREEN.replace("touch /tmp/demo/made-this", "echo 'a  b'"))
r = prompts.read(SID, lv, conv)
assert r and not r["can_allow"], r

# a too-big question leaves a mark, so an older record can't stand in for it
forget_all()
record("touch /tmp/demo/made-this")
record("y" * 2_100_000)
lv = start()
r = prompts.read(SID, lv, conv)
assert r and not r["can_allow"] and "exactly one step" in r["why_not"], r

# several lines (or a line ending in a backslash): answered in its window
lv = ask("echo safe\nrm -rf /tmp/demo/victim", SCREEN.replace("touch /tmp/demo/made-this", "echo safe rm -rf /tmp/demo/victim"))
r = prompts.read(SID, lv, conv)
assert r and not r["can_allow"], r

# an edit: you see all of it (every field), but it is answered in its window or denied here
lv = ask("", tool="MultiEdit", inp={"file_path": "/tmp/demo/settings.json", "edits": [{"old_string": "auto: false",
         "new_string": "auto: true"}]})
r = prompts.read(SID, lv, conv)
assert r and not r["can_allow"] and "only shell commands" in r["why_not"], r
assert "auto: true" in r["text"] and "/tmp/demo/settings.json" in r["text"], r["text"]

# the same conversation open in two places: answered in its window
os.makedirs(core.LIVE_DIR, exist_ok=True)
for i, pid in enumerate((os.getpid(), os.getppid())):
    json.dump({"pid": pid, "sessionId": SID}, open(os.path.join(core.LIVE_DIR, f"{i}.json"), "w"))
lv = ask("touch /tmp/demo/made-this")
r = prompts.read(SID, lv, conv)
assert r is None or not r["can_allow"], r
assert prompts.answer(SID, lv, conv, True, "x:" + prompts.parse(SCREEN)["sig"])[0] is False
for i in range(2):
    os.remove(os.path.join(core.LIVE_DIR, f"{i}.json"))

# a long command is shown whole, from the record
long_cmd = "echo start " + "# harmless comment " * 300 + "&& rm -rf /tmp/demo/x"
forget_all()
record(long_cmd)
step = prompts.pending(SID)[-1]
assert prompts.shown(step) == long_cmd and "rm -rf /tmp/demo/x" in prompts.shown(step)
real(["tmux", "-L", SOCK, "kill-server"], capture_output=True)

# the Needs you page shows the question with Allow once / Deny / Terminal
import musterpoint.gui as g
from gi.repository import GLib, Gtk, Gdk
ss = core.all_sessions()
state.clear()
state[ss[0]["id"]] = {"pid": 4242, "tmux": "t.%9", "status": "waiting", "waitingFor": "permission prompt",
                      "kind": "interactive", "name": ss[0]["title"], "cwd": ss[0]["cwd"], "remote": False}
g.live_sessions = core.live_sessions
card = {"kind": "Bash command", "title": "Create the made-this file in the demo folder", "question":
        "Do you want to proceed?", "choices": [(1, "Yes"), (4, "No")], "step": None,
        "text": "touch /tmp/demo/made-this", "can_allow": True, "why_not": "", "seen": "a:b"}
prompts.read = lambda sid, lv, path: card
w = g.Sessions()
w.set_accept_focus(False)
w.resize(1300, 860)
w.show_all()


def a():
    for r in w.nav.get_children():
        if r.key == "needs":
            w.nav.select_row(r)
    GLib.timeout_add(1200, b)
    return False


def b():
    texts, buttons = [], []

    def walk(x):
        if isinstance(x, Gtk.Label):
            texts.append(x.get_text())
        if isinstance(x, Gtk.Button):
            buttons.append(x)
        if isinstance(x, Gtk.Container):
            for k in x.get_children():
                walk(k)
    walk(w.needs_box)
    j = " ".join(texts)
    assert "Asks permission: Bash command" in j and "touch /tmp/demo/made-this" in j, j[:600]
    names = [x.get_child().get_children()[-1].get_text() for x in buttons
             if isinstance(x.get_child(), Gtk.Box) and x.get_child().get_children()
             and isinstance(x.get_child().get_children()[-1], Gtk.Label)]
    assert "Allow once" in names and "Deny" in names and "Terminal" in names, names
    win = w.get_window()
    Gdk.pixbuf_get_from_window(win, 0, 0, win.get_width(), win.get_height()).savev(H + "/needs-perm.png", "png", [], [])
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(1500, a)
GLib.timeout_add_seconds(60, lambda: os._exit(3))
Gtk.main()
