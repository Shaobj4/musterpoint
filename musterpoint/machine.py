"""What is using the computer, and which session started it.

sample() reads the processor, memory, temperature and graphics card, then groups every
program of yours by what started it:

  session  started by an open session (it runs under that session's own process)
  job      a background job (a systemd user service started on the fly, often by a session
           with systemd-run so it outlives the session); its session is found by its name or
           script appearing in a session's conversation, or by the folder it runs in
  service  a service of yours that is set up to run (a unit file you installed)
  app      a program you started (browser, game, launcher, terminal)
  system   the desktop itself (never paused)

Pausing freezes a group: its programs stop where they are and carry on from the same point
when resumed. A frozen program still holds its memory, including graphics memory.
Everything is read from /proc, /sys, systemctl and nvidia-smi, never guessed.
"""

import json
import os
import re
import signal
import subprocess
import time

from . import core

UID = os.getuid()
TICK = os.sysconf("SC_CLK_TCK")
PAGE = os.sysconf("SC_PAGE_SIZE")
PAUSED = os.path.join(core.STATE, "machine-paused.json")
# What counts as using real resources (Game mode pauses these)
HEAVY_CPU, HEAVY_RSS, HEAVY_GPU = 10.0, 300 * 2**20, 64 * 2**20
SELF_NAMES = ("musterpoint", "switchboard")
AGENTS = ("claude", "codex", "opencode", "goose", "qwen", "crush", "aider")
# Jobs and services for playing games are yours: Game mode never pauses them
GAMES = re.compile(r"steam|heroic|lutris|gamescope|retroarch|sunshine|moonlight|es-de|emulationstation|"
                   r"pcsx2|rpcs3|dolphin|ppsspp|duckstation|yuzu|ryujinx|bottles|game", re.I)
DESKTOP = re.compile(r"^(session-\d+\.scope|init\.scope|dbus.*|pipewire.*|wireplumber.*|pulseaudio.*|xdg-.*|"
                     r"gvfs.*|at-spi.*|gnome-.*|gsd-.*|csd-.*|org\.gnome\..*|org\.freedesktop\..*|evolution.*|"
                     r"gpg-agent.*|ssh-agent.*|tracker.*|filter-chain.*|obex.*|cinnamon.*|muffin.*|nemo.*|"
                     r"plasma.*|kde.*|kwin.*|ksmserver.*|xfce.*|xfwm.*|xfdesktop.*|mate-.*|marco.*|caja.*|"
                     r"lxqt.*|lxsession.*|budgie.*|plank.*|polkit.*|ibus.*|fcitx.*|blueman.*|nm-applet.*|"
                     r"systemd-.*|app-gnome-.*|app-cinnamon-.*|app-mate-.*|app-xfce.*|grub.*)$")
_units = {}                       # unit name -> its systemctl details (they don't change while it runs)
_owners = {}                      # unit name -> (session id, how) or None


def _boot():
    return _read("/proc/sys/kernel/random/boot_id").strip()


def _alive(pid, start):
    """Is this still the same program (a number can be given to a new program once one ends)?"""
    st = _read(f"/proc/{pid}/stat")
    try:
        return int(st[st.rindex(")") + 2:].split()[19]) == start
    except (ValueError, IndexError):
        return False


class Sampler:
    """Remembers the last reading, so the next one can say how busy things were in between."""

    def __init__(self):
        self.cpu = None           # (busy, total) ticks of the whole processor
        self.procs = {}           # (pid, start time) -> process ticks
        self.at = 0.0


def _read(path):
    try:
        with open(path) as fh:
            return fh.read()
    except OSError:
        return ""


def _cpu_total():
    f = _read("/proc/stat").split("\n", 1)[0].split()[1:]
    v = [int(x) for x in f[:8]] if f else [0]
    idle = v[3] + (v[4] if len(v) > 4 else 0)
    return sum(v) - idle, sum(v)


def _mem():
    m = {}
    for line in _read("/proc/meminfo").splitlines():
        k, _, rest = line.partition(":")
        if rest.strip():
            m[k] = int(rest.split()[0]) * 1024
    total = m.get("MemTotal", 0)
    return total - m.get("MemAvailable", total), total


def _temp():
    """The processor's temperature, from the sensor the system names for it (or None)."""
    best = None
    for h in sorted(os.listdir("/sys/class/hwmon")) if os.path.isdir("/sys/class/hwmon") else []:
        d = os.path.join("/sys/class/hwmon", h)
        name = _read(os.path.join(d, "name")).strip()
        if name not in ("k10temp", "coretemp", "zenpower", "cpu_thermal"):
            continue
        for f in sorted(os.listdir(d)):
            if f.startswith("temp") and f.endswith("_input"):
                lab = _read(os.path.join(d, f.replace("_input", "_label"))).strip()
                if name == "coretemp" and lab and not lab.startswith("Package"):
                    continue
                try:
                    best = int(_read(os.path.join(d, f))) / 1000
                except ValueError:
                    continue
                return best
    return best


def _nvidia():
    """({"name", "util", "mem_used", "mem_total", "temp", "power"}, {pid: graphics memory}) or (None, {})."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,"
                            "temperature.gpu,power.draw", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=4)
        if r.returncode:
            return None, {}
        num = lambda x: float(x) if re.match(r"^[\d.]+$", x) else None
        rows = [[x.strip() for x in l.split(",")] for l in r.stdout.splitlines() if l.count(",") >= 5]
        if not rows:
            return None, {}
        util = [num(p[1]) for p in rows if num(p[1]) is not None]
        temps = [num(p[4]) for p in rows if num(p[4]) is not None]
        power = [num(p[5]) for p in rows if num(p[5]) is not None]
        gpu = {"name": rows[0][0] + (f" ×{len(rows)}" if len(rows) > 1 else ""),
               "util": max(util) if util else None,
               "mem_used": sum((num(p[2]) or 0) for p in rows) * 2**20,
               "mem_total": sum((num(p[3]) or 0) for p in rows) * 2**20,
               "temp": max(temps) if temps else None, "power": sum(power) if power else None}
        t = subprocess.run(["nvidia-smi"], capture_output=True, text=True, timeout=4).stdout
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        return None, {}
    per = {}
    for m in re.finditer(r"\|\s+\d+\s+\S+\s+\S+\s+(\d+)\s+(?:C|G|C\+G)\s+.*?(\d+)MiB\s*\|", t):
        per[int(m[1])] = per.get(int(m[1]), 0) + int(m[2]) * 2**20
    return gpu, per


def _procs():
    """{pid: {"ppid", "comm", "ticks", "rss", "unit", "cmd", "start"}} for your own programs."""
    out = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            if os.stat(f"/proc/{d}").st_uid != UID:
                continue
            st = _read(f"/proc/{d}/stat")
            comm = st[st.index("(") + 1:st.rindex(")")]
            f = st[st.rindex(")") + 2:].split()
            rss = int(_read(f"/proc/{d}/statm").split()[1]) * PAGE
        except (OSError, ValueError, IndexError):
            continue
        cg = _read(f"/proc/{d}/cgroup").strip().rsplit("/", 1)[-1]
        cmd = _read(f"/proc/{d}/cmdline").replace("\0", " ").strip()
        out[int(d)] = {"ppid": int(f[1]), "comm": comm, "ticks": int(f[11]) + int(f[12]), "rss": rss,
                       "unit": cg, "cmd": cmd[:400], "start": int(f[19]), "state": f[0]}
    return out


def unit_info(unit):
    """What systemd knows about one of your services (cached while it runs)."""
    if unit not in _units:
        try:
            r = subprocess.run(["systemctl", "--user", "show", unit, "-p",
                                "Description,WorkingDirectory,FragmentPath,ActiveEnterTimestamp,FreezerState,"
                                "ExecStart"], capture_output=True, text=True, timeout=4)
            d = dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l)
        except (OSError, subprocess.SubprocessError):
            d = {}
        _units[unit] = d
    return _units[unit]


def _frozen_units(units):
    """Which of these services are frozen, asked of systemd in one go."""
    if not units:
        return set()
    try:
        r = subprocess.run(["systemctl", "--user", "show", "-p", "Id,FreezerState", *sorted(units)],
                           capture_output=True, text=True, timeout=4)
    except (OSError, subprocess.SubprocessError):
        return set()
    out = set()
    for block in r.stdout.split("\n\n"):
        d = dict(l.split("=", 1) for l in block.splitlines() if "=" in l)
        if d.get("FreezerState") == "frozen" and d.get("Id"):
            out.add(d["Id"])
    return out


def owner_of_job(unit, info, sessions):
    """(session id, how) for a background job, or None. How: "started it (its own command)" when the
    job's name or script is in a session's own commands, else "same folder"."""
    if unit in _owners:
        return _owners[unit]
    name = unit.rsplit(".", 1)[0]
    script = ""
    m = re.search(r"(/[\w./-]+\.(?:sh|py|js|ts))", info.get("Description", "") + " " + info.get("ExecStart", ""))
    if m:
        script = m[1]
    found = None
    since = time.time() - 3 * 86400
    unit_re = re.compile(r"(?:--unit[= ]|-u )['\"]?" + re.escape(name) + r"(?:\.service)?['\"]?(?:\s|$)")
    for s in sorted(sessions, key=lambda x: -x.get("mtime", 0)):
        if s.get("mtime", 0) < since or not s.get("path", "").endswith(".jsonl"):
            continue
        if any(started_job(cmd, unit_re, script) for cmd in _commands(s["path"])):
            found = (s["id"], "started it (its own command)")
            break
    if not found:
        wd = info.get("WorkingDirectory", "")
        same = [s for s in sessions if wd and s.get("cwd") == wd]
        if same:
            found = (max(same, key=lambda x: x.get("mtime", 0))["id"], "same folder")
    _owners[unit] = found
    return found


def _commands(path):
    """The shell commands a session ran, newest last (from the end of its conversation)."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            fh.seek(max(0, size - 6 * 2**20))
            tail = fh.read()
    except OSError:
        return []
    out = []
    for raw in tail.splitlines():
        if b"systemd-run" not in raw or b"tool_use" not in raw:
            continue
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        for c in ((e.get("message") or {}).get("content") or []) if isinstance(e, dict) else []:
            if isinstance(c, dict) and c.get("type") == "tool_use":
                cmd = (c.get("input") or {}).get("command")
                if isinstance(cmd, str) and "systemd-run" in cmd:
                    out.append(cmd)
    return out


def started_job(cmd, unit_re, script):
    """Does this one command start that job: a systemd-run naming its unit, or running its script?"""
    for part in re.split(r"&&|;|\|\||\n", cmd):
        if "systemd-run" not in part:
            continue
        if unit_re.search(part + " ") or (script and script in part):
            return True
    return False


def paused():
    try:
        with open(PAUSED) as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_paused(d):
    core._private_dir(core.STATE)
    core.atomic_write(PAUSED, json.dumps(d, indent=1))


def sample(sampler, live, sessions):
    """Everything the Machine page shows. live: open sessions (core.live_sessions())."""
    now = time.time()
    busy, total = _cpu_total()
    cpu = None
    if sampler.cpu and total > sampler.cpu[1]:
        cpu = 100.0 * (busy - sampler.cpu[0]) / (total - sampler.cpu[1])
    gap = (now - sampler.at) if sampler.at and now - sampler.at >= 0.1 else None
    procs = _procs()
    gpu, gmem = _nvidia()
    cores = os.cpu_count() or 1
    for pid, p in procs.items():
        prev = sampler.procs.get((pid, p["start"]))
        p["cpu"] = (100.0 * (p["ticks"] - prev) / TICK / gap) if gap and prev is not None and p["ticks"] >= prev else 0.0
        p["gpu"] = gmem.get(pid, 0)
    sampler.cpu, sampler.at = (busy, total), now
    sampler.procs = {(pid, p["start"]): p["ticks"] for pid, p in procs.items()}

    by_sess = {v["pid"]: sid for sid, v in live.items() if v.get("pid")}
    titles = {s["id"]: s["title"] for s in sessions}
    held = paused()
    groups = {}

    def owner_pid(pid):
        """The open session (or None) and the first service unit above this program."""
        seen, unit = 0, None
        while pid in procs and seen < 60:
            if pid in by_sess:
                return by_sess[pid], unit
            if procs[pid]["comm"] in SELF_NAMES:
                return "SELF", None
            u = procs[pid]["unit"]
            if unit is None and u.endswith(".service") and not DESKTOP.match(u):
                unit = u
            pid, seen = procs[pid]["ppid"], seen + 1
        return None, unit

    for pid, p in procs.items():
        sid, unit = owner_pid(pid)
        if sid == "SELF":
            key, kind = "self", "self"
        elif sid:
            key, kind = "session:" + sid, "session"
        elif unit:
            key = "unit:" + unit
            frag = unit_info(unit).get("FragmentPath", "")
            kind = "job" if "/transient/" in frag or not frag else "service"
        elif DESKTOP.match(p["unit"]) or not p["unit"]:
            key, kind = "system", "system"
        else:
            key, kind = "app:" + p["unit"], "app"
        g = groups.setdefault(key, {"key": key, "kind": kind, "procs": [], "cpu": 0.0, "rss": 0, "gpu": 0,
                                    "work_cpu": 0.0, "work_rss": 0, "work_gpu": 0})
        p["root"] = kind == "session" and pid in by_sess
        p["game"] = bool(GAMES.search(p["comm"] + " " + os.path.basename(p["cmd"].split(" ", 1)[0])))
        g["procs"].append(dict(p, pid=pid))
        g["cpu"] += p["cpu"]
        g["rss"] += p["rss"]
        g["gpu"] += p["gpu"]
        if not p["root"] and not p["game"]:           # what it runs: not the session itself, not a game
            g["work_cpu"] += p["cpu"]
            g["work_rss"] += p["rss"]
            g["work_gpu"] += p["gpu"]

    here = {k.split(":", 1)[1] for k in groups if k.startswith("unit:")}
    for u in [u for u in _units if u not in here]:
        _units.pop(u, None)
        _owners.pop(u, None)
    frozen = _frozen_units(here)
    out = []
    for key, g in groups.items():
        g["procs"].sort(key=lambda p: (-p["cpu"], -p["rss"]))
        top = g["procs"][0]
        g["paused"] = key in held
        g["owner"], g["how"] = None, ""
        if g["kind"] == "session":
            sid = key.split(":", 1)[1]
            g["owner"], g["how"] = sid, "started it"
            g["title"] = titles.get(sid, sid[:8])
            g["unit"] = ""
        elif g["kind"] in ("job", "service"):
            unit = key.split(":", 1)[1]
            info = unit_info(unit)
            g["unit"] = unit
            desc = info.get("Description", "")
            g["title"] = (desc if desc and not desc.startswith("/") else unit.rsplit(".", 1)[0])[:90]
            g["paused"] = g["paused"] or unit in frozen
            g["game"] = bool(GAMES.search(unit + " " + desc))
            if g["kind"] == "job":
                o = owner_of_job(unit, info, sessions)
                if o:
                    g["owner"], g["how"] = o
        elif g["kind"] == "app":
            g["unit"] = key.split(":", 1)[1]
            g["title"] = _app_name(g["procs"])
        elif g["kind"] == "self":
            g["unit"], g["title"] = "", "Musterpoint (its helper and local model)"
        else:
            g["unit"], g["title"] = "", "The desktop and system helpers"
        g["owner_title"] = titles.get(g["owner"], "") if g["owner"] else ""
        g.setdefault("game", False)
        g["heavy"] = g["work_cpu"] >= HEAVY_CPU or g["work_rss"] >= HEAVY_RSS or g["work_gpu"] >= HEAVY_GPU
        g["started"] = min(p["start"] for p in g["procs"])
        out.append(g)
    out.sort(key=lambda g: (-(g["gpu"] / 2**20 + g["cpu"] * 20 + g["rss"] / 2**24)))
    used, mtotal = _mem()
    return {"cpu": cpu, "cores": cores, "mem_used": used, "mem_total": mtotal, "temp": _temp(),
            "gpu": gpu, "igpu": _igpu(), "groups": out}


def _app_name(procs):
    """A readable name for a program you started: its main program's name."""
    names = [os.path.basename(p["cmd"].split(" ", 1)[0]) or p["comm"] for p in procs]
    for want in ("steam", "brave", "firefox", "chrome", "chromium", "heroic", "sunshine", "code", "lutris"):
        for n in names:
            if want in n.lower():
                return n
    top = max(procs, key=lambda p: (p["cpu"], p["rss"]))
    return (os.path.basename(top["cmd"].split(" ", 1)[0]) or top["comm"])[:60]


def _igpu():
    """Built-in graphics load in % (AMD), or None."""
    for d in sorted(os.listdir("/sys/class/drm")) if os.path.isdir("/sys/class/drm") else []:
        v = _read(os.path.join("/sys/class/drm", d, "device", "gpu_busy_percent")).strip()
        if v.isdigit():
            return int(v)
    return None


def _ctl(*args):
    """systemctl --user, never left hanging."""
    try:
        r = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=10)
        return r.returncode == 0, (r.stderr or r.stdout).strip()[:200]
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)[:200]


def pause(g):
    """Freeze one group (the session program itself and games are never frozen). Returns (ok, message)."""
    held = paused()
    if g["kind"] in ("system", "self"):
        return False, "the desktop and Musterpoint itself are never paused"
    if g["kind"] in ("job", "service", "app") and g.get("unit") and not any(p.get("game") for p in g["procs"]):
        ok, why = _ctl("freeze", g["unit"])
        if ok:
            held[g["key"]] = {"how": "freeze", "unit": g["unit"], "title": g["title"], "at": time.time(),
                              "boot": _boot()}
            try:
                _save_paused(held)
            except OSError as e:
                _ctl("thaw", g["unit"])               # no record, no pause: never leave it stuck
                return False, f"couldn't note the pause, so it was undone ({e})"
            return True, "paused"
    # a session's own programs (never the session itself, never a game), or when freezing isn't possible
    done = []
    for p in g["procs"]:
        if p.get("root") or p.get("game") or p["comm"] in AGENTS or not _alive(p["pid"], p["start"]):
            continue
        try:
            os.kill(p["pid"], signal.SIGSTOP)
            done.append([p["pid"], p["start"]])
        except OSError:
            pass
    if not done:
        return False, "nothing it runs can be paused (the session itself is waiting, not working)"
    held[g["key"]] = {"how": "stop", "pids": done, "title": g["title"], "at": time.time(), "boot": _boot()}
    try:
        _save_paused(held)
    except OSError as e:
        for pid, start in done:                       # no record, no pause
            if _alive(pid, start):
                try:
                    os.kill(pid, signal.SIGCONT)
                except OSError:
                    pass
        return False, f"couldn't note the pause, so it was undone ({e})"
    return True, f"paused {len(done)} program{'s' if len(done) != 1 else ''}"


def resume(key):
    """Unfreeze a group paused by pause(). The note is kept if it can't be resumed. Returns (ok, message)."""
    held = paused()
    h = held.get(key)
    if not h:
        if key.startswith("unit:"):             # frozen some other way: thaw it anyway
            ok, why = _ctl("thaw", key[5:])
            return ok, "resumed" if ok else why
        return False, "it wasn't paused here"
    if h.get("boot") and h["boot"] != _boot():
        ok, why = True, "the computer has restarted since, so it was already running again"
    elif h["how"] == "freeze":
        ok, why = _ctl("thaw", h["unit"])
    else:
        ok, why = True, ""
        for pid, start in h["pids"]:
            if _alive(pid, start):                # never a new program that got the same number
                try:
                    os.kill(pid, signal.SIGCONT)
                except OSError as e:
                    ok, why = False, str(e)
    if ok:
        held.pop(key, None)
        _save_paused(held)
    return ok, ("resumed" if ok and not why else why or "couldn't be resumed")


def game_mode_targets(snap):
    """The groups Game mode pauses: everything sessions started, and your services and jobs,
    that use real resources. Never your own programs (games, browser, launchers) or the desktop."""
    return [g for g in snap["groups"] if g["kind"] in ("session", "job", "service") and g["heavy"]
            and not g["paused"] and not g["game"]]
