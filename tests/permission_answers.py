"""Answer a session's permission question from Musterpoint (10 Dec, Paul: "ask the question for me to
accept, deny"). A pretend Claude in a private tmux shows the real question layout and records the key."""
import os, subprocess, sys, time, traceback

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
assert p["kind"] == "Bash command" and p["detail"] == "touch /tmp/demo/made-this", p
assert p["title"] == "Create the made-this file in the demo folder" and p["choices"][0] == (1, "Yes"), p
assert prompts.parse("❯ hello\n" + "─" * 30) is None
assert prompts.parse(SCREEN.replace("❯ 1. Yes", "❯ 1. Run it")) is not None   # parsed; answer() refuses it

rec = os.path.join(H, "got.txt")
fake = os.path.join(H, "fakeclaude.py")
open(fake, "w").write(
    "import sys, termios, tty, os\nprint(%r, flush=True)\nfd = sys.stdin.fileno()\nold = termios.tcgetattr(fd)\n"
    "tty.setraw(fd)\nc = os.read(fd, 1)\ntermios.tcsetattr(fd, termios.TCSADRAIN, old)\n"
    "open(%r, 'w').write('allowed' if c == b'1' else 'denied' if c == b'\\x1b' else repr(c))\n"
    "print('\\033[2J\\033[H❯ ', flush=True)\nimport time; time.sleep(30)\n" % (SCREEN, rec))


def start():
    for f in (rec,):
        if os.path.exists(f):
            os.remove(f)
    real(["tmux", "-L", SOCK, "kill-session", "-t", "t"], capture_output=True)
    run(["tmux", "-f", "/dev/null", "new-session", "-d", "-s", "t", "-x", "120", "-y", "40", sys.executable, fake])
    time.sleep(1.2)
    out = real(["tmux", "-L", SOCK, "list-panes", "-t", "t", "-F", "#{pane_id} #{pane_pid}"], capture_output=True,
               text=True).stdout.split()
    return out[0], int(out[1])


pane, pid = start()
lv = {"pid": pid, "tmux": "t." + pane, "status": "waiting", "waitingFor": "permission prompt", "kind": "interactive"}
state = {"x": dict(lv)}
core.live_sessions = lambda: {k: dict(v) for k, v in state.items()}
seen = prompts.read(lv)
assert seen and seen["sig"] == p["sig"], seen
# never when the question you saw has changed, or the session isn't waiting for permission
assert prompts.answer(lv, True, "something-else")[0] is False and not os.path.exists(rec)
state["x"]["status"] = "busy"
ok, why = prompts.answer(lv, True, seen["sig"])
assert not ok and "isn't waiting" in why and not os.path.exists(rec), why
state["x"]["status"] = "waiting"
ok, msg = prompts.answer(lv, True, seen["sig"])
time.sleep(0.4)
assert ok and open(rec).read() == "allowed", (ok, msg)
# deny presses Esc
pane, pid = start()
lv = dict(lv, pid=pid, tmux="t." + pane)
state["x"] = dict(lv)
ok, msg = prompts.answer(lv, False, prompts.read(lv)["sig"])
time.sleep(0.4)
assert ok and open(rec).read() == "denied", (ok, msg)
real(["tmux", "-L", SOCK, "kill-server"], capture_output=True)

# the Needs you page shows the question with Allow once / Deny / Terminal
import musterpoint.gui as g
from gi.repository import GLib, Gtk, Gdk
ss = core.all_sessions()
state.clear()
state[ss[0]["id"]] = {"pid": 4242, "tmux": "t.%9", "status": "waiting", "waitingFor": "permission prompt",
                      "kind": "interactive", "name": ss[0]["title"], "cwd": ss[0]["cwd"], "remote": False}
g.live_sessions = core.live_sessions
prompts.read = lambda lv: p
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
