"""The Machine page: what each session is using, pause and resume, Game mode (10 Dec, Paul:
"I want the GPU back for myself ... see what spawned each one")."""
import json, os, subprocess, sys, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
import musterpoint.gui as g
from gi.repository import GLib, Gtk
from musterpoint import core, machine

# a pretend session: a program called "claude" whose child keeps the processor busy
bindir = os.path.join(H, "fakeagent")
os.makedirs(bindir, exist_ok=True)
os.symlink(sys.executable, os.path.join(bindir, "claude"))
agent = subprocess.Popen([os.path.join(bindir, "claude"), "-c",
                          "import subprocess,time\n"
                          "c=subprocess.Popen(['" + sys.executable + "','-c','while True: pass'])\n"
                          "print(c.pid,flush=True)\ntime.sleep(120)"], stdout=subprocess.PIPE, text=True)
child = int(agent.stdout.readline())


def bye(code):
    """Never leave the busy test programs running, whatever happens."""
    for p in (child, agent.pid):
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
    assert ("session:" + sid) in machine.paused()
    ok, _ = machine.resume("session:" + sid)
    time.sleep(0.3)
    assert ok and state(child) != "T" and ("session:" + sid) not in machine.paused()
    # a background job is matched to the session whose own commands started it, else by folder
    s1 = ss[1]
    with open(s1["path"], "a") as fh:
        fh.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash",
                 "input": {"command": "systemd-run --user --unit=nightjob --collect python3 /x/digest.py"}}]}}) + "\n")
    os.utime(s1["path"])
    s1["mtime"] = time.time()
    o = machine.owner_of_job("nightjob.service", {"Description": "python3 /x/digest.py", "WorkingDirectory": "/nowhere"}, ss)
    assert o == (s1["id"], "named in its conversation"), o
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
        w.update_load()
        assert w.load_btn.get_label().startswith("CPU "), w.load_btn.get_label()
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
        w.machine_game(True)
        pump(0.5)
        assert state(child) == "T", "Game mode paused the busy job"
        assert "session:" + sid in machine.paused()["_game"]
        w.machine_game(False)
        pump(0.5)
        assert state(child) != "T" and not machine.paused().get("_game")
        w.ui["show_load"] = False
        w.update_load()
        assert not w.load_btn.get_visible(), "the top bar's line can be switched off"
        print("ALL PASSED")
        bye(0)

    GLib.timeout_add(1500, a)
    GLib.timeout_add_seconds(60, lambda: bye(3))
    Gtk.main()
except BaseException:
    traceback.print_exc()
    bye(4)
