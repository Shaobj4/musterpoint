"""The Machine page: what each session is using, pause and resume, Game mode (10 Dec, Paul:
"I want the GPU back for myself ... see what spawned each one")."""
import json, os, re, subprocess, sys, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
import musterpoint.gui as g
from gi.repository import GLib, Gtk
from musterpoint import core, machine

# a pretend session: a program called "claude" whose child keeps the processor busy
bindir = os.path.join(H, "fakeagent")
os.makedirs(bindir, exist_ok=True)
# (named "node", as Claude Code often is: the session program must be known by its number, not its name)
os.symlink(sys.executable, os.path.join(bindir, "node"))
os.symlink(sys.executable, os.path.join(bindir, "retroarch"))
agent = subprocess.Popen([os.path.join(bindir, "node"), "-c",
                          "import subprocess,time\n"
                          "c=subprocess.Popen(['" + sys.executable + "','-c','while True: pass'])\n"
                          "d=subprocess.Popen(['" + os.path.join(bindir, "retroarch") + "','-c','while True: pass'])\n"
                          "print(c.pid,d.pid,flush=True)\ntime.sleep(120)"], stdout=subprocess.PIPE, text=True)
child, game = map(int, agent.stdout.readline().split())


def bye(code):
    """Never leave the busy test programs running, whatever happens."""
    for p in (child, game, agent.pid):
        try:
            os.kill(p, 9)
        except OSError:
            pass
    os._exit(code)


sys.excepthook = lambda *a: (traceback.print_exception(*a), bye(4))
ss = core.all_sessions()
sid = ss[0]["id"]
live = {sid: {"pid": agent.pid, "status": "busy", "remote": False, "tmux": "", "kind": "interactive",
              "cwd": ss[0]["cwd"], "name": ss[0]["title"], "waitingFor": "", "bridge": ""}}
g.live_sessions = lambda *a, **k: {k: dict(v) for k, v in live.items()}
core.live_sessions = g.live_sessions


# This test must never pause or resume anything but its own pretend programs: the real services on
# the machine running it are left alone (10 Dec: it froze GitHub's own runner agent).
ctl_calls = []
machine._ctl = lambda *a: (ctl_calls.append(a), (True, ""))[1]
real_targets = machine.game_mode_targets
machine.game_mode_targets = lambda snap: [g for g in real_targets(snap) if g["key"] == "session:" + sid]


def state(pid):
    return open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[0]


try:
    smp = machine.Sampler()
    machine.sample(smp, live, ss)
    time.sleep(1.2)
    snap = machine.sample(smp, live, ss)
    grp = next(x for x in snap["groups"] if x["key"] == "session:" + sid)
    assert grp["kind"] == "session" and grp["owner"] == sid and grp["title"] == ss[0]["title"]
    assert grp["work_cpu"] > 50 and grp["heavy"], grp["work_cpu"]
    assert child in [p["pid"] for p in grp["procs"]] and agent.pid in [p["pid"] for p in grp["procs"]]
    assert grp in machine.game_mode_targets(snap)
    assert snap["mem_total"] > 0 and snap["cpu"] is not None
    ok, msg = machine.pause(grp)
    time.sleep(0.3)
    assert ok and state(child) == "T" and state(agent.pid) != "T", (msg, "the session itself keeps going")
    assert state(game) != "T", "a game a session started is never paused"
    assert ("session:" + sid) in machine.paused()
    ok, _ = machine.resume("session:" + sid)
    time.sleep(0.3)
    assert ok and state(child) != "T" and ("session:" + sid) not in machine.paused()
    # a number given to a new program is never signalled; a failed note undoes the pause
    start = next(p["start"] for p in grp["procs"] if p["pid"] == child)
    assert machine._alive(child, start) and not machine._alive(child, start + 1)
    real_save = machine._save_paused

    def broken(_d):
        raise OSError("disk full")
    machine._save_paused = broken
    ok, msg = machine.pause(grp)
    machine._save_paused = real_save
    time.sleep(0.2)
    assert not ok and "undone" in msg and state(child) != "T", msg
    # a resume that fails keeps its note, so Resume can be pressed again
    real_save({"unit:x.service": {"how": "freeze", "unit": "x.service", "title": "x", "at": 0, "boot": machine._boot()}})
    safe_ctl = machine._ctl
    machine._ctl = lambda *a: (False, "bus not reachable")
    ok, why = machine.resume("unit:x.service")
    machine._ctl = safe_ctl
    assert not ok and "unit:x.service" in machine.paused() and "bus" in why
    real_save({})
    # a background job is matched to the session whose own commands started it, else by folder
    s1 = ss[1]
    with open(s1["path"], "a") as fh:
        fh.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash",
                 "input": {"command": "systemd-run --user --unit=nightjob --collect python3 /x/digest.py"}}]}}) + "\n")
    os.utime(s1["path"])
    s1["mtime"] = time.time()
    o = machine.owner_of_job("nightjob.service", {"Description": "python3 /x/digest.py", "WorkingDirectory": "/nowhere"}, ss)
    assert o == (s1["id"], "started it (its own command)"), o
    # only an actual systemd-run command counts, not a conversation that merely mentions the name
    assert machine.started_job("cd /x && systemd-run --user --unit=nightjob python3 a.py", re.compile(r"(?:--unit[= ])nightjob(?:\s|$)"), "")
    assert not machine.started_job("echo unit=nightjob; systemctl status nightjob", re.compile(r"(?:--unit[= ])nightjob(?:\s|$)"), "")
    o = machine.owner_of_job("other.service", {"Description": "x", "WorkingDirectory": ss[2]["cwd"]}, ss)
    assert o and o[1] == "same folder", o
    assert machine.owner_of_job("lonely.service", {"Description": "x", "WorkingDirectory": "/none"}, ss) is None

    # the window: the top bar's line, the page, Game mode on and off
    w = g.Sessions()
    w.set_accept_focus(False)
    w.show_all()

    def pump(t=0.6):
        end = time.time() + t
        while time.time() < end:
            Gtk.main_iteration_do(False)
            time.sleep(0.01)

    def a():
        w.update_load(wait=True)
        assert w.load_btn.get_label().startswith("CPU "), w.load_btn.get_label()
        w.update_load(wait=True)                      # straight after: reused, never "all idle"
        busy = next(x for x in w._mach["groups"] if x["key"] == "session:" + sid)
        assert busy["work_cpu"] > 30, busy["work_cpu"]
        w.go_machine()
        pump()
        assert w.pages.get_visible_child_name() == "machine"
        texts = []

        def walk(x):
            if isinstance(x, Gtk.Label):
                texts.append(x.get_text())
            if isinstance(x, Gtk.Container):
                for k in x.get_children():
                    walk(k)
        walk(w.machine_box)
        joined = " ".join(texts)
        assert ss[0]["title"] in joined and "Game mode" in joined and "PROCESSOR" in joined, joined[:500]
        w.machine_game(True, wait=True)
        pump(0.5)
        assert state(child) == "T", "Game mode paused the busy job"
        assert state(game) != "T" and state(agent.pid) != "T", "never the game, never the session itself"
        assert "session:" + sid in machine.paused()["_game"]
        w.machine_game(False, wait=True)
        pump(0.5)
        assert state(child) != "T" and not machine.paused().get("_game")
        w.ui["show_load"] = False
        w.update_load(wait=True)
        assert not w.load_btn.get_visible(), "the top bar's line can be switched off"
        assert all(c[0] not in ("freeze", "thaw") or c[1] == "x.service" for c in ctl_calls), ctl_calls
        print("ALL PASSED")
        bye(0)

    GLib.timeout_add(1500, a)
    GLib.timeout_add_seconds(60, lambda: bye(3))
    Gtk.main()
except BaseException:
    traceback.print_exc()
    bye(4)
