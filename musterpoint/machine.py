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
DESKTOP = re.compile(r"^(session-\d+\.scope|init\.scope|dbus.*|pipewire.*|wireplumber.*|xdg-.*|gvfs.*|"
                     r"at-spi.*|gnome-.*|evolution.*|gpg-agent.*|tracker.*|filter-chain.*|obex.*|"
                     r"cinnamon.*|org\.gnome\..*|plasma.*|kde.*)$")
_units = {}                       # unit name -> its systemctl details (they don't change while it runs)
_owners = {}                      # unit name -> (session id, how) or None


class Sampler:
    """Remembers the last reading, so the next one can say how busy things were in between."""

    def __init__(self):
        self.cpu = None           # (busy, total) ticks of the whole processor
        self.procs = {}           # pid -> process ticks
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
        p = [x.strip() for x in r.stdout.splitlines()[0].split(",")]
        num = lambda x: float(x) if re.match(r"^[\d.]+$", x) else None
        gpu = {"name": p[0], "util": num(p[1]), "mem_used": (num(p[2]) or 0) * 2**20,
               "mem_total": (num(p[3]) or 0) * 2**20, "temp": num(p[4]), "power": num(p[5])}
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


def _frozen(unit):
    try:
        r = subprocess.run(["systemctl", "--user", "show", unit, "-p", "FreezerState", "--value"],
                           capture_output=True, text=True, timeout=4)
        return r.stdout.strip() == "frozen"
    except (OSError, subprocess.SubprocessError):
        return False


def owner_of_job(unit, info, sessions):
    """(session id, how) for a background job, or None. How: "named in its conversation" when the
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
    needles = [n.encode() for n in (f"unit={name}", f"unit {name}", f"unit={unit}") if n]
    if script:
        needles.append(os.path.basename(script).encode())
    for s in sorted(sessions, key=lambda x: -x.get("mtime", 0)):
        if s.get("mtime", 0) < since or not s.get("path", "").endswith(".jsonl"):
            continue
        try:
            size = os.path.getsize(s["path"])
            with open(s["path"], "rb") as fh:
                fh.seek(max(0, size - 6 * 2**20))
                tail = fh.read()
        except OSError:
            continue
        if any(n in tail for n in needles[:3]) or (script and needles[-1] in tail and b"systemd-run" in tail):
            found = (s["id"], "named in its conversation")
            break
    if not found:
        wd = info.get("WorkingDirectory", "")
        same = [s for s in sessions if wd and s.get("cwd") == wd]
        if same:
            found = (max(same, key=lambda x: x.get("mtime", 0))["id"], "same folder")
    _owners[unit] = found
    return found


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
    gap = max(0.5, now - sampler.at) if sampler.at else None
    procs = _procs()
    gpu, gmem = _nvidia()
    cores = os.cpu_count() or 1
    for pid, p in procs.items():
        prev = sampler.procs.get(pid)
        p["cpu"] = (100.0 * (p["ticks"] - prev) / TICK / gap) if gap and prev is not None and p["ticks"] >= prev else 0.0
        p["gpu"] = gmem.get(pid, 0)
    sampler.cpu, sampler.at = (busy, total), now
    sampler.procs = {pid: p["ticks"] for pid, p in procs.items()}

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
        g["procs"].append(dict(p, pid=pid))
        g["cpu"] += p["cpu"]
        g["rss"] += p["rss"]
        g["gpu"] += p["gpu"]
        if not (kind == "session" and pid in by_sess):  # what it runs, not the session program itself
            g["work_cpu"] += p["cpu"]
            g["work_rss"] += p["rss"]
            g["work_gpu"] += p["gpu"]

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
            g["paused"] = g["paused"] or _frozen(unit)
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
        g["started"] = top["start"]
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


def pause(g):
    """Freeze one group. Returns (ok, message)."""
    held = paused()
    if g["kind"] in ("system", "self"):
        return False, "the desktop and Musterpoint itself are never paused"
    if g["kind"] in ("job", "service", "app") and g.get("unit"):
        r = subprocess.run(["systemctl", "--user", "freeze", g["unit"]], capture_output=True, text=True)
        if r.returncode == 0:
            held[g["key"]] = {"how": "freeze", "unit": g["unit"], "title": g["title"], "at": time.time()}
            _save_paused(held)
            return True, "paused"
    # a session's own programs (never the session itself), or when freezing isn't possible
    pids = [p["pid"] for p in g["procs"] if p["comm"] not in AGENTS]
    done = []
    for pid in pids:
        try:
            os.kill(pid, signal.SIGSTOP)
            done.append(pid)
        except OSError:
            pass
    if not done:
        return False, "nothing it runs can be paused (the session itself is waiting, not working)"
    held[g["key"]] = {"how": "stop", "pids": done, "title": g["title"], "at": time.time()}
    _save_paused(held)
    return True, f"paused {len(done)} program{'s' if len(done) != 1 else ''}"


def resume(key):
    """Unfreeze a group paused by pause(). Returns (ok, message)."""
    held = paused()
    h = held.pop(key, None)
    if not h:
        if key.startswith("unit:"):             # frozen some other way: thaw it anyway
            r = subprocess.run(["systemctl", "--user", "thaw", key[5:]], capture_output=True, text=True)
            return r.returncode == 0, "resumed" if r.returncode == 0 else r.stderr.strip()[:200]
        return False, "it wasn't paused here"
    if h["how"] == "freeze":
        r = subprocess.run(["systemctl", "--user", "thaw", h["unit"]], capture_output=True, text=True)
        ok = r.returncode == 0
    else:
        ok = True
        for pid in h["pids"]:
            try:
                os.kill(pid, signal.SIGCONT)
            except OSError:
                pass                              # it has ended meanwhile
    _save_paused(held)
    return ok, "resumed" if ok else "couldn't be resumed"


def game_mode_targets(snap):
    """The groups Game mode pauses: everything sessions started, and your services and jobs,
    that use real resources. Never your own programs (games, browser, launchers) or the desktop."""
    return [g for g in snap["groups"] if g["kind"] in ("session", "job", "service") and g["heavy"]
            and not g["paused"] and not g["game"]]
