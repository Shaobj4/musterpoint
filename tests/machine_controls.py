"""The Machine page's controls (10 Dec, Paul: "the full functionality of my old power app, and timer
apps ... change between power modes, fan modes"). Pretend tools record what they were asked to do;
the real ones (and real sleep) are never reachable from here."""
import json, os, stat, sys, time, traceback

H = os.environ["HOME"]
assert H == os.environ["SB_TEST_HOME"]
sys.path.insert(0, os.environ["SB_CODE"])
sys.excepthook = lambda *a: (traceback.print_exception(*a), os._exit(4))
fake = os.path.join(H, "fakectl")
os.makedirs(fake, exist_ok=True)
log = os.path.join(H, "ctl.log")
# only system folders and our pretend tools on the path: nothing from a real home folder
os.environ["PATH"] = fake + ":" + ":".join(p for p in os.environ["PATH"].split(":")
                                           if p.startswith(("/usr", "/bin", "/sbin")) and "local" not in p)


def tool(name, body):
    p = os.path.join(fake, name)
    open(p, "w").write("#!/bin/sh\necho \"" + name + " $*\" >> " + log + "\n" + body + "\n")
    os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
    return p


tool("powerprofilesctl", 'case "$1" in get) echo performance;; list) printf "  power-saver:\\n    Driver: x\\n\\n'
     '  balanced:\\n    Driver: x\\n\\n* performance:\\n    Driver: x\\n";; esac')
fans = tool("fanctl", "")
sleeper = tool("pretend-sleep", 'case "$1" in status) echo "Pending: nothing.";; esac')
alarm = tool("pretend-alarm", 'case "$1" in json) echo \'{"alarms": [{"id": "9ea78e", "time": "07:40", "days": '
                                 '["mo","fr"], "sound": "music", "enabled": true, "label": "Mon, Fri"}], "next": {"label": '
                                 '"Mon 07:40"}, "ringing": false}\';; esac')
for real in ("systemctl", "xset"):
    tool(real, "exit 1")                              # a call to any of these would be recorded, never acted on
from musterpoint import config, hardware, core
config.CFG["fan_command"] = fans + " {mode}"
config.CFG["sleep_tool"] = sleeper
config.CFG["alarm_tool"] = alarm
calls = lambda: open(log).read().splitlines() if os.path.exists(log) else []

assert hardware.power_modes() == (["power-saver", "balanced", "performance"], "performance")
assert hardware.set_power_mode("balanced")[0] and "powerprofilesctl set balanced" in calls()
assert hardware.set_power_mode("x; rm -rf /")[0] is False
assert hardware.set_fans("max")[0] and calls()[-1].endswith("fanctl max")
assert hardware.set_fans("turbo")[0] is False
assert hardware._wake_args(("in", "30")) == ["--wake-in", "30"]
assert hardware._wake_args(("at", "07:00")) == ["--wake", "07:00"]
assert hardware._wake_args(("at", "7am; reboot")) == [] and hardware._wake_args(("none",)) == ["--no-wake"]
assert hardware.sleep_when_done(("in", "30"))[0] and calls()[-1].endswith("pretend-sleep when-done --wake-in 30")
assert hardware.sleep_status() == ""
# the schedule: alarms through the alarm tool, every value checked first
odd = tool("odd-alarm", """echo '{"alarms": [{"id": "9ea78e", "time": "07:40", "days": 7, "label": 5, "enabled": "yes"},
 {"id": "../x", "time": "1"}, "junk"], "next": 3, "ringing": "no"}'""")
config.CFG["alarm_tool"] = odd
d = hardware.alarms()
assert [a["id"] for a in d["alarms"]] == ["9ea78e"] and d["alarms"][0]["days"] == [] and d["alarms"][0]["enabled"] is False
assert d["alarms"][0]["label"] == "5" and d["next"] is None and d["ringing"] is False
config.CFG["alarm_tool"] = alarm
d = hardware.alarms()
assert d["alarms"][0]["time"] == "07:40" and d["next"]["label"] == "Mon 07:40"
assert hardware.alarm_add("06:45", ["sa", "mo"], "beep")[0] and calls()[-1].endswith("pretend-alarm add 06:45 --days mo,sa --sound beep")
assert hardware.alarm_add("25:00", [], "music")[0] is False and hardware.alarm_add("07:00", ["xx"], "music")[0] is False
assert hardware.alarm_add("07:00", [], "siren")[0] is False
assert hardware.alarm_set("9ea78e", on=False)[0] and calls()[-1].endswith("pretend-alarm set 9ea78e --off")
assert hardware.alarm_set("../x", on=True)[0] is False and hardware.alarm_rm("9ea78e")[0]
lv = hardware.levels()
assert isinstance(lv.get("fans"), list) and isinstance(lv.get("drives"), list)

# the page: gauges, a line of facts, and the controls acting through the pretend tools
import musterpoint.gui as g
from gi.repository import GLib, Gtk
g.live_sessions = lambda *a, **k: {}
core.live_sessions = g.live_sessions
w = g.Sessions()
w.set_accept_focus(False)
w.show_all()


def pump(t=0.8):
    end = time.time() + t
    while time.time() < end:
        Gtk.main_iteration_do(False)
        time.sleep(0.01)


def a():
    w.go_machine()
    pump(1.5)
    assert w.pages.get_visible_child_name() == "machine"
    assert {"cpu", "mem"} <= set(w._gauges), w._gauges.keys()
    assert w._ctl["mode:performance"].get_active() and not w._ctl["mode:balanced"].get_active()
    n = len(calls())
    w._ctl["mode:balanced"].set_active(True)          # a click on Balanced
    pump(1.5)
    assert "powerprofilesctl set balanced" in calls()[n:], calls()[n:]
    other = "auto" if w._ctl["fans:max"].get_active() else "max"   # whichever isn't pressed now
    w._ctl["fans:" + other].set_active(True)
    pump(1.5)
    assert any(c.endswith("fanctl " + other) for c in calls()[n:]), calls()[n:]
    texts = []

    def walk(x):
        if isinstance(x, Gtk.Label):
            texts.append(x.get_text())
        if isinstance(x, Gtk.Container):
            for k in x.get_children():
                walk(k)
    pump(1.0)
    walk(w._sched_box)
    j = " ".join(texts)
    assert "Schedule" in j and "07:40" in j and "Mo, Fr" in j and "next: Mon 07:40" in j, j
    w._wake.set_active_id("in:60")
    w._sleep("done")
    pump(0.5)
    assert any(c.endswith("pretend-sleep when-done --wake-in 60") for c in calls()), calls()[-3:]
    w._sleep("cancel")
    pump(1.0)
    assert any(c.endswith("pretend-sleep cancel") for c in calls())
    # without a sleep tool, the window itself watches the sessions, and sleeps only after 10 quiet minutes
    config.CFG["sleep_tool"] = "none"
    slept = []
    hardware.sleep_now = lambda wake=None, force=False: (slept.append(1), (True, "ok"))[1]
    w._sleep("done")
    assert w._watch_done and w._watch_sessions() is True and not slept
    # an open session of another tool shows "idle" but is still writing: that counts as work
    ss = core.all_sessions()
    other = {ss[0]["id"]: {"pid": 1, "status": "idle", "kind": "agent", "tmux": "", "cwd": "", "name": "x"}}
    g.live_sessions = lambda *a, **k: dict(other)
    os.utime(ss[0]["path"])
    w._quiet_since = time.time() - 601
    assert w._watch_sessions() is True and not slept, "still working: no sleep"
    old_t = time.time() - 700
    os.utime(ss[0]["path"], (old_t, old_t))
    w._quiet_since = time.time() - 601
    assert w._watch_sessions() is False
    pump(1.0)
    assert slept == [1]
    acted = [c for c in calls() if c.startswith(("systemctl", "xset")) and not c.startswith("systemctl --user show")]
    assert not acted, acted
    print("ALL PASSED")
    os._exit(0)


GLib.timeout_add(1500, a)
GLib.timeout_add_seconds(60, lambda: os._exit(3))
Gtk.main()
