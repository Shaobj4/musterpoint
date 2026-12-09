#!/usr/bin/env python3
"""Take the pictures for the README and the moving demo, from made-up sessions only.

    tools/screenshots.py OUT_FOLDER

Run it on a desktop (or under xvfb-run). It makes its own made-up home folder, starts
Musterpoint in it, and writes the pictures and demo.gif into OUT_FOLDER. Needs ffmpeg and Pillow.
"""
import json, os, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.environ.get("SB_SHOTS_HOME") is None:          # first run: make a home, then run again inside it
    out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "shots")
    os.makedirs(out, exist_ok=True)
    home = tempfile.mkdtemp(prefix="musterpoint-shots-")
    subprocess.run([sys.executable, os.path.join(HERE, "tools", "make-demo.py"), home], check=True,
                   stdout=subprocess.DEVNULL)
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "XDG_STATE_HOME", "XDG_CONFIG_HOME",
                                                           "XDG_DATA_HOME", "CODEX_HOME")}
    env.update(HOME=home, SB_SHOTS_HOME=home, SB_SHOTS_OUT=out, WEBKIT_DISABLE_COMPOSITING_MODE="1")
    try:
        r = subprocess.run([sys.executable, "-B", os.path.abspath(__file__)], env=env, timeout=240)
    finally:
        subprocess.run([sys.executable, os.path.join(HERE, "tools", "make-demo.py"), "--stop"], env=env)
        shutil.rmtree(home, ignore_errors=True)
    sys.exit(r.returncode)

H, OUT = os.environ["SB_SHOTS_HOME"], os.environ["SB_SHOTS_OUT"]
assert os.path.expanduser("~") == H
sys.path.insert(0, HERE)
import musterpoint.gui as g                       # first: it chooses GTK 3
from gi.repository import Gdk, GLib, Gtk
from musterpoint import core

W = H + "/code/shopfront"
os.makedirs(W, exist_ok=True)
with open(W + "/deploy.sh", "w") as fh:
    fh.write("echo deploying\n")
with open(W + "/login.md", "w") as fh:
    fh.write("# Login fix\n\nThe session cookie is now **Lax**, so Safari keeps it.\n\n- 42 login tests pass\n"
             "- Ready for staging\n")
ss = core.all_sessions()
s = next(x for x in ss if x["title"].startswith("Fix the login"))
garden = next(x for x in ss if x["title"].startswith("Garden"))
mk = lambda st: {"status": st, "remote": True, "tmux": "t.%1", "name": "n", "pid": 1, "kind": "interactive",
                 "cwd": "", "waitingFor": "", "bridge": "", "since": 0}
live = {s["id"]: mk("idle"), garden["id"]: mk("busy"),
        next(x for x in ss if x["title"].startswith("Tidy"))["id"]: mk("waiting")}
g.live_sessions = lambda *a, **k: {k: dict(v) for k, v in live.items()}
core.live_sessions = g.live_sessions
iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
A = lambda c: json.dumps({"type": "assistant", "timestamp": iso, "cwd": W, "message": {"content": c}}) + "\n"
with open(s["path"], "a") as fh:
    fh.write(A([{"type": "tool_use", "id": "a", "name": "Write", "input": {"file_path": W + "/login.md"}}])
             + json.dumps({"type": "user", "timestamp": iso, "message": {"content": [
                 {"type": "tool_result", "tool_use_id": "a", "content": "ok"}]}}) + "\n"
             + A([{"type": "text", "text": "The fix is in and all 42 login tests pass. I wrote it up in "
                   "`login.md`.\n\nTo put it on staging, run:\n\n```bash\ncd ~/code/shopfront && ./deploy.sh\n```"}]))
w = g.Sessions()
w.set_accept_focus(False)
w.set_focus_on_map(False)
w.show_all()


def shot(name, win=None, crop=True):
    x = (win or w).get_window()
    Gdk.pixbuf_get_from_window(x, 0, 0, x.get_width(), x.get_height()).savev(OUT + "/" + name, "png", [], [])


def nav(k):
    for r in w.nav.get_children():
        if getattr(r, "key", None) == k:
            w.nav.select_row(r)


def dialog():
    return [x for x in Gtk.Window.list_toplevels() if isinstance(x, Gtk.Dialog) and x.get_visible()][0]


steps = []


def step(ms, fn):
    steps.append((ms, fn))


def run_next():
    if steps:
        ms, fn = steps.pop(0)
        GLib.timeout_add(ms, lambda: (fn(), run_next(), False)[2])


def size():
    w.unmaximize()
    w.resize(1640, 900)
    w.size_col.set_min_width(150)
    w.show_log.set_active(False)
    core.CFG["demo"] = False                         # no "this is the demo" line in the pictures
    w.show_note()


step(3000, lambda: (size(), w.tick(), w.go_to(garden["id"])))
step(1800, lambda: shot("main.png"))
step(100, lambda: nav("needs"))
step(1500, lambda: shot("needs.png"))
step(100, lambda: nav("today"))
step(1500, lambda: shot("today.png"))
step(100, lambda: nav("usage"))
step(1800, lambda: shot("usage.png"))
step(100, lambda: (nav("all"), w.search_btn.set_active(True), w.search.set_text("cookie")))
step(2200, lambda: shot("search.png"))
step(100, lambda: (w.search.set_text(""), w.gist_ai.set_active(False), w.gist.set_active(True),
                   w.search.set_text("the one where we sorted the holiday photos into folders")))
step(300, lambda: w.run_gist())
step(6000, lambda: shot("describe.png"))
step(100, lambda: (w.search.set_text(""), w.gist.set_active(False), w.search_btn.set_active(False)))
step(600, lambda: (w.show_chat(s["id"]), w.chat.files_btn.set_active(True)))
step(3200, lambda: w.chat.panel.show(W + "/login.md"))
step(1600, lambda: shot("chat.png"))


def pick():
    GLib.timeout_add(1000, lambda: (shot("next-step.png", dialog()), dialog().response(Gtk.ResponseType.CANCEL), False)[2])
    w.on_pickup(s["id"])


step(100, pick)
step(800, lambda: (w.hide_chat(), core.update_state(lambda st: st["handovers"].update(
    {garden["id"]: {"path": H + "/h.md", "asked": time.time(), "phase": "queued", "check": True, "notes": "",
                    "why": "it is working"}})), w.show_hands(live)))
step(1400, lambda: shot("handover.png"))
step(100, lambda: (core.update_state(lambda st: st["handovers"].clear()), w.show_hands(live)))


def pause_window():
    GLib.timeout_add(1000, lambda: (shot("pause.png", dialog()), dialog().response(Gtk.ResponseType.CANCEL), False)[2])
    w.on_pause_reboot("pause")


step(100, pause_window)


def new_session():
    from musterpoint.newsession import NewSessionDialog
    d = NewSessionDialog(w, W)
    d.show_all()
    d.set_accept_focus(False)
    w._new = d


step(300, new_session)
step(1200, lambda: shot("new-session-where.png", w._new))
step(100, lambda: w._new.step(1))
step(900, lambda: shot("new-session-how.png", w._new))
step(100, lambda: w._new.destroy())


def reader():
    from musterpoint.reader import Reader
    r = Reader(w, s)
    r.set_accept_focus(False)
    r.show_all()
    r.resize(1000, 820)
    w._reader = r


step(300, reader)
step(2500, lambda: shot("reader.png", w._reader))
step(100, lambda: w._reader.destroy())
THEMES = ["One Dark", "Catppuccin Latte", "Newspaper", "Nord", "Solarized Light", "Dracula"]
for n, t in enumerate(THEMES):
    step(300, lambda t=t: (w.set_theme(t), w.go_to(s["id"])))
    step(1300, lambda n=n: shot(f"theme-{n}.png"))
step(100, lambda: (print("PASSED"), os._exit(0)))
run_next()
GLib.timeout_add_seconds(200, lambda: os._exit(3))
Gtk.main()
