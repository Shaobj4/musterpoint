"""The computer's own levels and controls, for the Machine page: power mode, fans and sleep.

Levels are read from /sys, /proc and nvidia-smi (never guessed; a missing sensor is left out).
Controls use what is already set up on this computer, and nothing needs a new password:

  power mode   powerprofilesctl (power-profiles-daemon), the same switch as the desktop's own
  fans         the fan command you name in the settings ("fan_command", with {mode} for auto or max;
               it must already work without a password); otherwise the fans are shown, not switched
  sleep        the sleep tool you name in the settings ("sleep_tool": a program that understands
               now / when-done / cancel / status / screens-off, and --wake-in / --wake / --no-wake),
               or the system's own suspend; "when my sessions finish" and "screens off" work either way
"""

import glob
import json
import os
import re
import shutil
import subprocess
import time

from . import config, core

FAN_MAX = os.path.join(core.STATE, "fan-max.json")


def _read(path):
    try:
        with open(path) as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _num(path, div=1.0):
    v = _read(path)
    try:
        return float(v) / div
    except ValueError:
        return None


def _hwmons():
    for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        yield d, _read(os.path.join(d, "name"))


def _run(argv, timeout=10):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return r.returncode == 0, (r.stdout or r.stderr).strip()
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)


# ---- levels ---------------------------------------------------------------------------------

def levels():
    """Extra levels beyond machine.sample(): {"cpu_mhz", "cpu_mhz_max", "cpu_watts", "swap_used",
    "swap_total", "fans": [{"rpm", "max"}], "fan_mode", "drives": [°C], "mains", "battery"}."""
    out = {}
    freqs = [_num(f, 1000) for f in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq")]
    freqs = [f for f in freqs if f]
    if freqs:
        out["cpu_mhz"] = sum(freqs) / len(freqs)
        out["cpu_mhz_top"] = max(freqs)
    top = [_num(f, 1000) for f in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/cpuinfo_max_freq")]
    if any(top):
        out["cpu_mhz_max"] = max(t for t in top if t)
    mem = {}
    for line in _read("/proc/meminfo").splitlines():
        k, _, rest = line.partition(":")
        if rest.strip():
            mem[k] = int(rest.split()[0]) * 1024
    if mem.get("SwapTotal"):
        out["swap_total"] = mem["SwapTotal"]
        out["swap_used"] = mem["SwapTotal"] - mem.get("SwapFree", 0)
    fans, drives = [], []
    for d, name in _hwmons():
        if name == "amdgpu" and "cpu_watts" not in out:
            vram = _num(os.path.join(d, "device", "mem_info_vram_total"))
            if vram is not None and vram <= 4 * 2**30:  # an AMD processor's built-in graphics, not a card
                w = _num(os.path.join(d, "power1_average"), 1e6) or _num(os.path.join(d, "power1_input"), 1e6)
                if w:
                    out["cpu_watts"] = w
        dev = os.path.realpath(os.path.join(d, "device")) if os.path.exists(os.path.join(d, "device")) else d
        own = {"0": "max", "1": "manual", "2": "auto"}.get(_read(os.path.join(d, "pwm1_enable")))
        for f in sorted(glob.glob(os.path.join(d, "fan[0-9]*_input"))):
            rpm = _num(f)
            if rpm is not None:                       # each fan with its own controller's mode
                fans.append({"rpm": rpm, "key": f"{dev}:{name}:{os.path.basename(f)}", "mode": own})
        if name in ("nvme", "drivetemp"):
            t = _num(os.path.join(d, "temp1_input"), 1000)
            if t:
                drives.append(t)
    learned = _fan_max(fans)
    for f in fans:
        f["max"] = learned.get(f["key"])
    modes = {f["mode"] for f in fans if f["mode"]}
    out["fans"], out["drives"] = fans, drives
    out["fan_mode"] = modes.pop() if len(modes) == 1 else ("mixed" if modes else None)
    for ps in sorted(glob.glob("/sys/class/power_supply/*")):
        typ = _read(os.path.join(ps, "type"))
        if typ == "Mains" and _read(os.path.join(ps, "online")):
            out["mains"] = out.get("mains") or _read(os.path.join(ps, "online")) == "1"
        elif typ == "Battery":
            cap = _num(os.path.join(ps, "capacity"))
            if cap is not None:
                out.setdefault("batteries", []).append({"percent": cap, "status": _read(os.path.join(ps, "status"))})
    if out.get("batteries"):
        out["battery"] = out["batteries"][0]
    return out


def _fan_max(fans):
    """Each fan's real top speed, learned the first time it is seen running at full speed."""
    try:
        with open(FAN_MAX) as fh:
            known = json.load(fh)
        known = known if isinstance(known, dict) else {}
    except (OSError, ValueError):
        known = {}
    changed = False
    for f in fans:
        if f.get("mode") == "max":                     # only a fan its own controller runs at full speed
            if f["rpm"] > known.get(f["key"], 0):
                known[f["key"]] = f["rpm"]
                changed = True
    if changed:
        try:
            core._private_dir(core.STATE)
            core.atomic_write(FAN_MAX, json.dumps(known))
        except OSError:
            pass
    return known


# ---- power mode -----------------------------------------------------------------------------

def power_modes():
    """(available modes, current) from powerprofilesctl, or (None, None) when it isn't here."""
    if not shutil.which("powerprofilesctl"):
        return None, None
    ok, cur = _run(["powerprofilesctl", "get"], 5)
    ok2, lst = _run(["powerprofilesctl", "list"], 5)
    modes = re.findall(r"^\s*\*?\s*([\w-]+):\s*$", lst, re.M) if ok2 else []
    if not ok or not modes:
        return None, None                              # the service isn't running: say so, offer nothing
    order = ["power-saver", "balanced", "performance"]
    modes = sorted(set(modes), key=lambda m: order.index(m) if m in order else 9)
    return modes, cur.strip()


def set_power_mode(mode):
    if not re.fullmatch(r"[\w-]{1,40}", mode or ""):
        return False, "not a power mode"
    return _run(["powerprofilesctl", "set", mode], 10)


# ---- fans -----------------------------------------------------------------------------------

def fan_command():
    """The command that switches the fans, as a list ending just before the mode, or None."""
    cmd = (config.CFG.get("fan_command") or "").strip()
    return cmd or None                                 # a template with {mode}


def set_fans(mode):
    """mode: auto or max. Returns (ok, message)."""
    if mode not in ("auto", "max"):
        return False, "fans can be auto or max"
    cmd = fan_command()
    if cmd is None:
        return False, "no fan control is set up (Settings: fan_command)"
    if isinstance(cmd, str):
        import shlex
        argv = [a.replace("{mode}", mode) for a in shlex.split(cmd)]
        if "{mode}" not in cmd:
            argv.append(mode)
    else:
        argv = cmd + [mode]
    ok, msg = _run(argv, 15)
    if not ok and "password" in msg.lower():
        msg = "the fan command needs a password; set up its passwordless rule first"
    return ok, msg or ("fans " + mode)


# ---- sleep ----------------------------------------------------------------------------------

def sleep_tool():
    """The sleep tool named in the settings, if it is here, else None (the system's own suspend)."""
    name = os.path.expanduser((config.CFG.get("sleep_tool") or "").strip())
    if not name or name == "none":
        return None
    p = name if os.path.isabs(name) else shutil.which(name)
    return p if p and os.path.exists(p) and os.access(p, os.X_OK) else None


def _wake_args(wake):
    if not wake:
        return []
    if wake[0] == "in":
        return ["--wake-in", str(int(wake[1]))]
    if wake[0] == "at" and re.fullmatch(r"\d{1,2}:\d{2}", wake[1]):
        return ["--wake", wake[1]]
    if wake[0] == "none":
        return ["--no-wake"]
    return []


def sleep_now(wake=None, force=False):
    tool = sleep_tool()
    if tool:
        return _run([tool, "now", *_wake_args(wake)] + (["--force"] if force else []), 30)
    return _run(["systemctl", "suspend"], 15)


def sleep_when_done(wake=None):
    """Sleep once every Claude session is quiet. (Without a sleep tool the window watches instead.)"""
    tool = sleep_tool()
    if tool:
        return _run([tool, "when-done", *_wake_args(wake)], 30)
    return None, "watched by this window"


def sleep_cancel():
    tool = sleep_tool()
    if tool:
        return _run([tool, "cancel"], 15)
    return None, "watched by this window"


def sleep_status():
    """One line: what is pending, or "" when nothing is."""
    tool = sleep_tool()
    if not tool:
        return ""
    ok, out = _run([tool, "status"], 15)
    first = out.splitlines()[0] if out else ""
    m = re.match(r"Pending:\s*(.*)", first)
    if m:
        return "" if m[1].strip().rstrip(".").lower() == "nothing" else m[1].strip()
    return ""


def screens_off():
    tool = sleep_tool()
    if tool:
        return _run([tool, "screens-off"], 15)
    if shutil.which("xset"):
        return _run(["xset", "dpms", "force", "off"], 10)
    return False, "can't switch the screens off here"


# ---- schedule (alarms) ----------------------------------------------------------------------
#
# Through the alarm tool you name in the settings ("alarm_tool": a program that understands
# json / add HH:MM [--days mo,tu,..] [--sound music|beep] / set ID [--time] [--days] [--sound]
# [--on|--off] / rm ID / stop). Every value is checked before it is passed on.

DAYS = ("mo", "tu", "we", "th", "fr", "sa", "su")


def alarm_tool():
    name = os.path.expanduser((config.CFG.get("alarm_tool") or "").strip())
    if not name:
        return None
    p = name if os.path.isabs(name) else shutil.which(name)
    return p if p and os.path.exists(p) and os.access(p, os.X_OK) else None


def alarms():
    """{"alarms": [{"id", "time", "days", "sound", "enabled", "label"}], "next", "ringing"} or None."""
    tool = alarm_tool()
    if not tool:
        return None
    ok, out = _run([tool, "json"], 10)
    try:
        d = json.loads(out) if ok else None
    except ValueError:
        d = None
    if not isinstance(d, dict) or not isinstance(d.get("alarms"), list):
        return None
    good = []
    for a in d["alarms"]:                              # only well-formed alarms are shown or changed
        if not isinstance(a, dict) or not isinstance(a.get("id"), str) or not re.fullmatch(r"[0-9a-f]{4,16}", a["id"]):
            continue
        days = a.get("days") if isinstance(a.get("days"), list) else []
        good.append({"id": a["id"], "time": str(a.get("time", ""))[:5],
                     "days": [x for x in days if x in DAYS], "sound": a.get("sound") if a.get("sound") in ("music", "beep") else "beep",
                     "enabled": a.get("enabled") is True, "label": str(a.get("label") or "")[:60]})
    nxt = d.get("next")
    return {"alarms": good, "ringing": d.get("ringing") is True,
            "next": {"label": str(nxt.get("label") or nxt.get("time") or "")[:60]} if isinstance(nxt, dict)
            else (str(nxt)[:60] if isinstance(nxt, str) else None)}


def _alarm_args(time_=None, days=None, sound=None):
    args = []
    if time_ is not None:
        if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", time_ or ""):
            raise ValueError("a time like 07:30")
        args.append(time_)
    if days is not None:
        if days == "once" or not days:
            args += ["--days", "once"] if days == "once" else []
        elif all(d in DAYS for d in days):
            args += ["--days", ",".join(d for d in DAYS if d in days)]
        else:
            raise ValueError("days are mo, tu, we, th, fr, sa, su")
    if sound is not None:
        if sound not in ("music", "beep"):
            raise ValueError("the sound is music or beep")
        args += ["--sound", sound]
    return args


def alarm_add(time_, days, sound):
    tool = alarm_tool()
    if not tool:
        return False, "no alarm tool is set up (Settings: alarm_tool)"
    try:
        args = _alarm_args(time_, list(days) or None, sound)
    except ValueError as e:
        return False, str(e)
    return _run([tool, "add", *args], 10)


def alarm_set(aid, on=None, time_=None, days=None, sound=None):
    tool = alarm_tool()
    if not tool:
        return False, "no alarm tool is set up (Settings: alarm_tool)"
    if not re.fullmatch(r"[0-9a-f]{4,16}", aid or ""):
        return False, "not an alarm"
    args = []
    try:
        if time_ is not None:
            args += ["--time", _alarm_args(time_)[0]]
        args += _alarm_args(None, days, sound)
    except ValueError as e:
        return False, str(e)
    if on is not None:
        args.append("--on" if on else "--off")
    return _run([tool, "set", aid, *args], 10)


def alarm_rm(aid):
    tool = alarm_tool()
    if not tool or not re.fullmatch(r"[0-9a-f]{4,16}", aid or ""):
        return False, "not an alarm"
    return _run([tool, "rm", aid], 10)


def alarm_stop():
    tool = alarm_tool()
    return _run([tool, "stop"], 10) if tool else (False, "no alarm tool is set up")
