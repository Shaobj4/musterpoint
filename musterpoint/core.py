"""
Musterpoint — a desktop musterpoint for your Claude Code sessions (unofficial).

The window:
  Views      All · Needs you · Today · Usage · Favourites · Open now ·
             topic groups (sorted by your local model) · Archived
  Each row   status (working / needs you / open / on your phone), title, group
             and first words, folder, last active, size
  Details    summary by your local model: about, done, still to do, waiting on
             you; how it started; last thing you asked; tokens used
  Actions    Open (resume with Remote Control) · Show window · Phone on/off ·
             Read (chat view) · Rename · Favourite · Group · Archive · Fork ·
             Export to Markdown · Move to folder · Bin (30 days, restore) ·
             Pause & reboot (reopens everything after login)
  Search     inside every conversation, matching line highlighted
  Keys       Enter open/show · Space read · F2 rename · Ctrl+D favourite ·
             Delete → Bin · Ctrl+F search · F11 full screen · right-click for more

The background helper (musterpoint --watch, starts at login): alerts when a
session needs you or finishes while you're elsewhere; keeps summaries, groups and
the search index fresh; writes the Today digest each morning.

Command line:
  musterpoint --list [--all]        the sessions in a terminal
  musterpoint --snapshot / --reopen what's open / reopen after a reboot
  musterpoint --summarise ID        summary by the local model
  musterpoint --digest              write today's digest now
  musterpoint --delete / --restore ID, --bin, --empty-bin [--yes]
  musterpoint --move ID... FOLDER   make sessions belong to another folder
  musterpoint --phone-on / --phone-off ID
  musterpoint --pause-plan          what Pause & reboot would close
  musterpoint --watch / --stop-watch   run / stop the background helper
  musterpoint --phone-page          run the private phone page (if switched on)
  musterpoint --stop-phone-page [--off]   stop it (and switch it off)
  musterpoint --today               open the window on the Today page

Reads Claude Code's files (~/.claude/projects, ~/.claude/sessions) and never
edits them. Its own data: ~/.local/state/musterpoint/ and
~/.local/share/musterpoint/bin. Settings: ~/.config/musterpoint/config.json.
Nothing leaves this machine.
"""

import contextlib
import errno
import fcntl
import filecmp
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import sys
import time

from .config import CFG, USER, HOME as _HOME

HOME = os.path.expanduser("~")
PROJECTS = os.path.join(HOME, ".claude", "projects")
LIVE_DIR = os.path.join(HOME, ".claude", "sessions")
STATE = os.path.join(HOME, ".local", "state", "musterpoint")
INDEX = os.path.join(STATE, "index-v5.json")     # cache: titles per file
HOMES = os.path.join(STATE, "homes.json")        # sessions moved to a new folder
OPEN_SET = os.path.join(STATE, "last-open.json")  # what was open, newest
PREV_SET = os.path.join(STATE, "prev-boot-open.json")  # what was open before this boot


def _find_claude():
    """Claude Code's program. Menus often start programs without your terminal's PATH, so
    the installer notes where it was ("claude_bin" in the settings)."""
    for p in (CFG.get("claude_bin"), shutil.which("claude"),
              os.path.join(HOME, ".local", "bin", "claude"),
              os.path.join(HOME, ".claude", "local", "claude")):
        p = os.path.expanduser(p) if isinstance(p, str) and p else ""
        if p and os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return ""


CLAUDE = _find_claude() or os.path.join(HOME, ".local", "bin", "claude")


def no_claude():
    """Why no session can be opened, or ""."""
    if CFG.get("demo"):
        return "this is the demo: its made-up sessions can't be opened"
    return "" if os.access(CLAUDE, os.X_OK) else (
        "Claude Code wasn't found. Install it, or set \"claude_bin\" to its full path in "
        "~/.config/musterpoint/config.json")


def clean_env():
    """The environment for a new terminal: not inside this tmux or this Claude session, and
    able to find Claude and the Node it may run on."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TMUX", "CLAUDECODE", "CLAUDE_CODE"))}
    d = os.path.dirname(CLAUDE)
    if d and d not in env.get("PATH", "").split(":"):
        env["PATH"] = env.get("PATH", "/usr/bin:/bin") + ":" + d
    return env


def wayland():
    return os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))

# Musterpoint's icon: the installed theme icon if present, else the file shipped with it
ICON_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
                         "data", "musterpoint.svg")
ICON = ICON_FILE if os.path.exists(ICON_FILE) else "musterpoint"
# How to start Musterpoint itself (for autostart entries and relaunching)
SELF = (os.environ.get("MUSTERPOINT_BIN") or shutil.which("musterpoint")
        or os.path.join(HOME, ".local", "bin", "musterpoint"))
TMUX_SESSION = "switchboard"
SMALL = 30 * 1024
SESSION_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def tmux_safe(text):
    """tmux expands #(...) and #{...} in names and start directories (it would run
    the command), so every # is doubled: tmux turns ## back into a plain #."""
    return str(text).replace("#", "##")


def _sync(path):
    """Make sure a file or folder is really on the drive, not only in memory."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass                                         # some drives can't: nothing more to do
    finally:
        os.close(fd)


def _sync_tree(path):
    if os.path.islink(path):
        return
    if os.path.isdir(path):
        for d, _s, fs in os.walk(path):
            for f in fs:
                if not os.path.islink(os.path.join(d, f)):
                    _sync(os.path.join(d, f))
            _sync(d)
    else:
        _sync(path)


def atomic_write(path, text, mode=None, safe=False):
    """Write a file in one step, via a temporary file unique to this writer, so two
    writers (the window and the background helper) can never clash. safe: also wait
    until it would survive a power cut."""
    import tempfile
    d = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=".sb-", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", errors="replace") as fh:
            fh.write(text)
            if safe:
                fh.flush()
                os.fsync(fh.fileno())
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, path)
        if safe:
            _sync(d)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _private_dir(path):
    """Musterpoint keeps copies of conversation text (search index, summaries):
    keep its folders readable by you only."""
    os.makedirs(path, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass        # under this, a conversation is a one-line test


# ---- reading the conversations ----------------------------------------------

HALF = re.compile(rb"\\u[dD][89a-fA-F]")


def _whole(x):
    """Half an emoji (text cut in the middle) can't be shown, searched or saved."""
    if isinstance(x, str):
        return x.encode("utf-8", "replace").decode()
    if isinstance(x, list):
        return [_whole(v) for v in x]
    if isinstance(x, dict):
        return {_whole(k): _whole(v) for k, v in x.items()}
    return x


def record(raw):
    """One line of a conversation as a record, or None if it isn't one."""
    try:
        e = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(e, dict):
        return None
    return _whole(e) if HALF.search(raw) else e


def _lines(fh, start, length):
    fh.seek(start)
    chunk = fh.read(length)
    lines = chunk.split(b"\n")
    if start > 0:
        lines = lines[1:]            # first line is cut in half: skip it
    for raw in lines:
        e = record(raw)
        if e is not None:
            yield e


# Claude Code writes its own notes into a conversation as if you had typed them, each
# inside one of these. Anything else starting with "<" is yours.
NOTES = re.compile(r"<(?:task-notification|local-command-\w+|command-(?:name|message|args)|"
                   r"system-reminder|bash-(?:input|stdout|stderr)|user-prompt-submit-hook|"
                   r"user-memory-input|session-start-hook|new-diagnostics|ide_\w+|"
                   r"environment_context|user_instructions|turn_aborted|permissions instructions|"
                   r"recommended_plugins|app-context|collaboration_mode|multi_agent_\w+|"
                   r"skills_instructions|subagent_notification)[\s>]")


def _prompt_text(entry):
    """The text a person typed, or '' for tool results and system notes."""
    if entry.get("type") != "user" or entry.get("isMeta"):
        return ""
    m = entry.get("message")
    c = m.get("content") if isinstance(m, dict) else None
    if isinstance(c, list):
        c = " ".join(str(x.get("text") or "") for x in c if isinstance(x, dict)
                     and x.get("type") == "text")
    c = c.strip() if isinstance(c, str) else ""
    return "" if NOTES.match(c) else c


def read_meta(path, before=None):
    """Folder, title and first words of one conversation (secrets hidden), reading
    only its two ends (some files are hundreds of MB; the title is re-written near the end)."""
    from .redact import redact
    sid = os.path.basename(path)[:-len(".jsonl")]
    size = os.path.getsize(path)
    meta = {"id": sid, "cwd": "", "custom": "", "ai": "", "last_prompt": "",
            "first_prompt": "", "cwds": []}
    with open(path, "rb") as fh:
        for e in _lines(fh, 0, 256 * 1024):
            if not meta["cwd"] and isinstance(e.get("cwd"), str):
                meta["cwd"] = e["cwd"]
            if not meta["first_prompt"]:
                meta["first_prompt"] = redact(_prompt_text(e))[:200]
            if meta["cwd"] and meta["first_prompt"]:
                break
        tail = 4 * 1024 * 1024
        for e in _lines(fh, max(0, size - tail), tail):
            t = e.get("type")
            txt = lambda k: e[k] if isinstance(e.get(k), str) else ""
            if t == "custom-title" and txt("customTitle"):
                meta["custom"] = redact(txt("customTitle"))
            elif t == "ai-title" and txt("aiTitle"):
                meta["ai"] = redact(txt("aiTitle"))
            elif t == "last-prompt" and txt("lastPrompt"):
                meta["last_prompt"] = redact(txt("lastPrompt"))[:200]
            if not meta["cwd"] and txt("cwd"):
                meta["cwd"] = txt("cwd")
            if txt("cwd") and txt("cwd") not in meta["cwds"]:
                meta["cwds"].append(txt("cwd"))
        if size > tail and not (meta["custom"] or meta["ai"]):
            if before and (before.get("custom") or before.get("ai")):
                meta["custom"], meta["ai"] = before.get("custom") or "", before.get("ai") or ""
            else:                                     # named long ago: look once through it all
                fh.seek(0)
                for raw in fh:
                    if fh.tell() > size - tail:
                        break
                    if b'-title"' not in raw or len(raw) > 4000:
                        continue
                    e = record(raw) or {}
                    for kind, key, to in (("custom-title", "customTitle", "custom"),
                                          ("ai-title", "aiTitle", "ai")):
                        if e.get("type") == kind and isinstance(e.get(key), str) and e[key]:
                            meta[to] = redact(e[key])
    return meta


def folder_key(path):
    """How Claude Code names a project folder: every character that is not a
    letter or digit becomes '-'. /home/sam/project -> -home-sam-project"""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def load_homes():
    try:
        with open(HOMES) as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def home_of(meta, folder, homes):
    """The folder a session opens in: the one matching where its file is filed.
    A session moved by this tool has no matching path inside it until it is next
    used, so the move is recorded in homes.json."""
    h = homes.get(meta["id"])
    if isinstance(h, str) and h and folder_key(h) == folder:      # a damaged entry is ignored
        return h
    for c in [meta["cwd"]] + meta.get("cwds", []):
        if c and folder_key(c) == folder:
            return c
    return meta["cwd"]


def title_of(m):
    return (m.get("custom") or m.get("ai") or m.get("first_prompt")
            or m.get("last_prompt") or m["id"][:8]).replace("\n", " ")[:90]


_models = {}


def model_of(s):
    """The model a session last used, by its short name ("Opus 5.5"), or ""."""
    key = (s["path"], s["size"])
    if key not in _models:
        found = ""
        try:
            with open(s["path"], "rb") as fh:
                fh.seek(max(0, s["size"] - 400_000))
                for raw in reversed(fh.read().splitlines()):
                    if b'"assistant"' not in raw or b'"model"' not in raw:
                        continue
                    try:
                        e = json.loads(raw)
                    except ValueError:
                        continue
                    if not isinstance(e, dict) or not isinstance(e.get("message"), dict):
                        continue
                    m = e["message"].get("model") if e.get("type") == "assistant" else ""
                    if isinstance(m, str) and m and not m.startswith("<") and not e.get("isSidechain"):
                        found = m
                        break
        except OSError:
            pass
        _models[key] = short_model(found)
        if len(_models) > 4000:
            _models.clear()
    return _models.get(key, "")


def short_model(m):
    """claude-opus-5-5 -> Opus 5.5; other names are only trimmed."""
    m = re.sub(r"\[[^\]]*\]$", "", m)
    p = re.match(r"^claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-\d{6,})?$", m)
    if p:
        return p[1].capitalize() + " " + p[2] + (f".{p[3]}" if p[3] else "")
    return m.rsplit("/", 1)[-1][:24]


def is_small(s):
    """Too small to be worth listing (Claude's test sessions; copies are always short)."""
    return s["size"] < SMALL and s.get("agent", "claude") == "claude"


partial = [False]                    # True when the last list missed a folder it couldn't read


def all_sessions():
    """Every conversation on disk, newest first. Uses a cache so only files that
    changed since last time are read again."""
    try:
        with open(INDEX) as fh:
            cache = json.load(fh)
        cache = cache if isinstance(cache, dict) else {}
    except (OSError, ValueError):
        cache = {}
    fresh, out = {}, []
    partial[0] = False
    homes = load_homes()
    places = [(PROJECTS, folder, False) for folder in
              (os.listdir(PROJECTS) if os.path.isdir(PROJECTS) else [])]
    # sessions archived with their files moved out: ARCHIVE/<id>/files/projects/<folder>/
    for sid in (os.listdir(ARCHIVE) if os.path.isdir(ARCHIVE) else []):
        pdir = os.path.join(ARCHIVE, sid, "files", "projects")
        if SESSION_ID.match(sid) and os.path.isdir(pdir):
            places += [(pdir, f, True) for f in os.listdir(pdir)]
    for root, folder, in_archive in places:
        d = os.path.join(root, folder)
        try:
            names = os.listdir(d)
        except OSError:
            partial[0] = True                        # some sessions are missing from this list
            continue
        for n in names:
            if not n.endswith(".jsonl") or not SESSION_ID.match(n[:-6]):
                continue
            p = os.path.join(d, n)
            try:
                st = os.stat(p)
            except OSError:
                continue
            c = cache.get(p)
            c = c if isinstance(c, dict) and isinstance(c.get("meta"), dict) else None
            if c and c.get("size") == st.st_size and c.get("mtime") == st.st_mtime:
                meta = c["meta"]
            else:
                try:
                    meta = read_meta(p, c["meta"] if c and c["size"] <= st.st_size else None)
                except Exception:                    # one odd file must not hide the others
                    continue
            fresh[p] = {"size": st.st_size, "mtime": st.st_mtime, "meta": meta}
            out.append(dict(meta, path=p, size=st.st_size, mtime=st.st_mtime,
                            title=title_of(meta), cwd=home_of(meta, folder, homes),
                            in_archive=in_archive))
    from . import agents
    agents.FOLDERS.update(m["cwd"] for m in out if m.get("cwd"))
    try:
        agents.sync()
    except Exception:                                # another agent's files must never
        pass                                         # stop Claude's own list
    for agent, sid, real, p in agents.places():
        try:
            st = os.stat(p)
            c = cache.get(p)
            c = c if isinstance(c, dict) and isinstance(c.get("meta"), dict) else None
            meta = c["meta"] if c and c.get("size") == st.st_size and c["mtime"] == st.st_mtime \
                else read_meta(p)
        except Exception:
            continue
        fresh[p] = {"size": st.st_size, "mtime": st.st_mtime, "meta": meta}
        out.append(dict(meta, path=p, size=st.st_size, mtime=st.st_mtime, title=title_of(meta),
                        in_archive=False, agent=agent, real=real))
        if meta.get("cwd"):                          # Aider keeps its chats in project folders:
            agents.FOLDERS.add(meta["cwd"])          # look in every folder any tool has worked in
    try:                                             # only a shortcut: a full disk must not
        os.makedirs(STATE, exist_ok=True)            # stop the list
        atomic_write(INDEX, json.dumps(fresh))
    except OSError:
        pass
    st = load_state()
    fav, arch = set(st["fav"]), set(st["archived"])
    for s in out:
        s["claude_title"] = s["title"]
        if st["names"].get(s["id"]):
            s["title"] = st["names"][s["id"]]
        s["fav"] = s["id"] in fav
        s["archived"] = s["id"] in arch or s["in_archive"]
        s["group"] = group_of(s["id"], st)
    return sorted(out, key=lambda s: s["mtime"], reverse=True)


# ---- what is running right now ------------------------------------------------

WORKING = ("busy", "shell")          # Claude is thinking, or running a command


def _is_claude(pid):
    """True if process pid is Claude Code itself (its program name is claude, or
    it is node running Claude Code), not just anything mentioning 'claude'."""
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            parts = [x.decode(errors="replace") for x in fh.read().split(b"\0") if x]
    except OSError:
        return False
    if not parts:
        return False
    if os.path.basename(parts[0]) == "claude" or "/claude/versions/" in parts[0]:
        return True
    return os.path.basename(parts[0]).startswith("node") and any(
        "claude-code" in x or os.path.basename(x) == "claude" for x in parts[1:3])


_last_live = {}


def _last_live_put(name, sid, info):
    _last_live[name] = (sid, info)
    return info


def live_sessions():
    """{session id: info} for every Claude session running at this moment."""
    out = {}
    try:
        names = os.listdir(LIVE_DIR)
    except OSError:
        names = []                                   # no Claude yet: other tools may be running
    for n in names:
        if not n.endswith(".json"):
            continue
        try:
            with open(os.path.join(LIVE_DIR, n)) as fh:
                d = json.load(fh)
            pid = int(d["pid"])
            # The file can outlive its process (a crash, a power cut), so check
            # the process is really there and really Claude.
            if not _is_claude(pid):
                continue
        except (OSError, ValueError, KeyError, TypeError):
            # half-written just now? If that process is Claude, count it as open with
            # the last thing known about it, so nothing is moved from under it
            old = _last_live.get(n)
            if old and _is_claude(old[1]["pid"]):
                out[old[0]] = old[1]
            continue
        if not isinstance(d.get("sessionId") or "", str):
            continue
        out[d.get("sessionId") or ""] = _last_live_put(n, d.get("sessionId") or "", {
            "pid": pid, "cwd": d.get("cwd", ""), "name": d.get("name", ""),
            "status": d.get("status", ""), "remote": bool(d.get("bridgeSessionId")),
            "waitingFor": d.get("waitingFor") or "",
            "tmux": d.get("tmux", ""), "kind": d.get("kind", ""),
            "bridge": d.get("bridgeSessionId") or "",
            "since": d.get("statusUpdatedAt") if isinstance(d.get("statusUpdatedAt"), (int, float)) else 0})
    from . import agents
    out.update(agents.live())
    return out


def boot_time():
    with open("/proc/stat") as fh:
        for line in fh:
            if line.startswith("btime"):
                return int(line.split()[1])
    return 0


def boot_id():
    """This start of the computer. Unlike a time, setting the clock doesn't change it."""
    try:
        with open("/proc/sys/kernel/random/boot_id") as fh:
            return fh.read().strip()
    except OSError:
        return boot_time()


def this_boot(v):
    """Is v (as saved in a file) this start? Older files hold the start time."""
    return v == boot_id() or isinstance(v, (int, float)) and abs(v - boot_time()) < 120


def snapshot(live=None, sessions=None):
    """Remember which sessions are open (one writer at a time)."""
    os.makedirs(STATE, exist_ok=True)
    with open(OPEN_SET + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        # who is open now, not when someone last looked: an older look saved late would
        # take sessions off the list of what to reopen
        return _snapshot(live_sessions(), sessions)


def _snapshot(live=None, sessions=None):
    """Remember which sessions are open. Only ever written while some are open,
    so the first look after a reboot cannot wipe the list it is meant to restore."""
    live = live_sessions() if live is None else live
    interactive = {k: v for k, v in live.items() if k and v["kind"] == "interactive"}
    if not interactive:
        return None
    titles = {s["id"]: s["title"] for s in (sessions or [])}
    rec = {"saved_at": time.time(), "boot": boot_id(),
           "sessions": [{"id": k, "cwd": v["cwd"], "title": titles.get(k, v["name"])}
                        for k, v in sorted(interactive.items())]}
    try:
        with open(OPEN_SET) as fh:
            old = json.load(fh)
        if [s["id"] for s in old["sessions"]] == [s["id"] for s in rec["sessions"]] \
                and old.get("boot") == rec["boot"]:
            return old                       # nothing changed, keep the file quiet
        if this_boot(old.get("boot")) and len(rec["sessions"]) < len(old["sessions"]) and (
                os.path.exists(REOPEN_FLAG) or time.time() < load_state()["lost"].get("expected", 0) + 120):
            return old                       # they are being closed for a restart: keep the full list
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    os.makedirs(STATE, exist_ok=True)
    # The first save after a reboot would overwrite the list of what was open
    # BEFORE it; keep that one aside so "Reopen what was open before" still works.
    try:
        with open(OPEN_SET) as fh:
            old = json.load(fh)
        if not this_boot(old.get("boot")):
            os.replace(OPEN_SET, PREV_SET)
    except (OSError, ValueError, AttributeError):
        pass
    try:
        atomic_write(OPEN_SET, json.dumps(rec, indent=1), safe=True)
    except OSError:
        pass
    return rec


def claude_link(lv):
    """The claude.ai address of an open, phone-connected session, or ""."""
    b = (lv or {}).get("bridge") or ""
    return f"https://claude.ai/code/{b}" if re.match(r"^session_[A-Za-z0-9]{8,64}$", b) else ""


def open_claude_link(link):
    """Open it where you chose ("claude_links" in config.json: "app" or "browser").
    Returns (ok, message)."""
    app = shutil.which("xdg-mime") and subprocess.run(
        ["xdg-mime", "query", "default", "x-scheme-handler/claude"],
        capture_output=True, text=True).stdout.strip()
    use = CFG.get("claude_links") == "app" and app
    url = "claude://" + link[len("https://"):] if use else link
    try:
        subprocess.Popen(["xdg-open", url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        return False, f"couldn't open it: {e}"
    return True, "opened in the Claude app" if use else "opened at claude.ai in your browser"


def note_lost(prev, live):
    """Several sessions gone between two looks (seconds apart) means something closed
    them together: a crash, or a terminal shut with all its tabs. Remember them, so
    they can be reopened. Returns how many. Sessions Musterpoint closes itself are
    expected: see expect_closed()."""
    rec = load_state()["lost"]
    if any(i in live for i in rec.get("ids", [])):    # back again: no longer lost
        update_state(lambda st: st["lost"].update(
            ids=[i for i in st["lost"].get("ids", []) if i not in live]))
    gone = [k for k, v in prev.items() if k and k not in live and v.get("kind") == "interactive"]
    if len(gone) < 2 or time.time() - load_state()["lost"].get("expected", 0) < 120:
        return 0

    def put(st):
        old = st["lost"]
        ids = old.get("ids", []) if this_boot(old.get("boot")) else []
        st["lost"] = {"ids": ids + [g for g in gone if g not in ids], "when": time.time(),
                      "boot": boot_id()}
    update_state(put)
    return len(gone)


def expect_closed():
    """Musterpoint is about to close sessions on purpose."""
    update_state(lambda st: st["lost"].update(expected=time.time()))


def lost_sessions(live):
    """Ids closed together during this boot and not open again."""
    rec = load_state()["lost"]
    if not this_boot(rec.get("boot")):
        return []
    return [i for i in rec.get("ids", []) if i not in live]


def scrub_old_copies(who="helper"):
    """Hide secrets in what older versions stored (summaries, digests, title cache).
    Once for the helper and once for the window: an older window may still have been
    open, and storing things, when the helper did it."""
    for old in ("index.json", "index-v2.json", "index-v3.json"):
        try:
            os.unlink(os.path.join(STATE, old))
        except OSError:
            pass
    if who in load_state().get("scrubbed", []):
        return 0
    from .redact import redact_all
    n = 0
    for d in (SUMMARY_DIR, DIGEST_DIR):
        for f in (os.listdir(d) if os.path.isdir(d) else []):
            p = os.path.join(d, f)
            try:
                with open(p) as fh:
                    old = json.load(fh)
            except (OSError, ValueError):
                continue
            new = redact_all(old)
            if new != old:
                atomic_write(p, json.dumps(new, indent=1))
                n += 1
    update_state(lambda st: st.setdefault("scrubbed", []).append(who))
    return n


def before_reboot(sessions):
    """The sessions to bring back after a reboot, and how we know.

    Best: the list saved while they were open (if saved before this boot).
    With no list saved before this start, nothing is offered.
    """
    bt = boot_time()
    for path in (OPEN_SET, PREV_SET):
        try:
            with open(path) as fh:
                rec = json.load(fh)
            if not this_boot(rec.get("boot")):
                ids = [s["id"] for s in rec["sessions"]]
                when = time.strftime("%d %b %H:%M", time.localtime(rec["saved_at"]))
                return ids, f"open before the reboot (saved {when})"
        except (OSError, ValueError, KeyError):
            continue
    # No list saved before this start: offer nothing, rather than guess (a guess offered
    # sessions that had simply been used that evening)
    return [], "nothing was saved before this start"


# ---- opening ------------------------------------------------------------------

def rc_name(title):
    """A name that can never be read as an option."""
    return title.strip().lstrip("-").strip()[:60] or "session"


TERMINALS = ["gnome-terminal", "ptyxis", "konsole", "xfce4-terminal", "kitty", "alacritty", "wezterm",
             "ghostty", "foot", "kgx", "tilix", "mate-terminal", "x-terminal-emulator", "xterm"]


def _terminal():
    want = CFG.get("terminal", "auto")
    if want and want != "auto":
        return want if shutil.which(want) else None
    return next((t for t in TERMINALS if shutil.which(t)), None)


def run_in_terminal(title, cwd, argv):
    """Open a new terminal window in cwd running argv. Returns (ok, message)."""
    t = _terminal()
    if not t:
        return False, ("no terminal program found; set \"terminal\" in "
                       "~/.config/musterpoint/config.json")
    if t == "gnome-terminal":
        cmd = [t, "--window", f"--title={title}", f"--working-directory={cwd}", "--"] + argv
    elif t == "konsole":
        cmd = [t, "--workdir", cwd, "-e"] + argv
    elif t in ("xfce4-terminal", "mate-terminal", "tilix"):
        cmd = [t, f"--title={title}", f"--working-directory={cwd}", "-x"] + argv
    elif t == "kitty":
        cmd = [t, "--title", title, "--directory", cwd] + argv
    elif t == "alacritty":
        cmd = [t, "--title", title, "--working-directory", cwd, "-e"] + argv
    elif t == "wezterm":
        cmd = [t, "start", "--cwd", cwd, "--"] + argv
    elif t == "ptyxis":
        cmd = [t, "--new-window", "-T", title, "-d", cwd, "--"] + argv
    elif t == "ghostty":
        cmd = [t, f"--title={title}", f"--working-directory={cwd}", "-e"] + argv
    elif t == "foot":
        cmd = [t, f"--title={title}", f"--working-directory={cwd}"] + argv
    elif t == "kgx":
        cmd = [t, f"--title={title}", f"--working-directory={cwd}", "--"] + argv
    else:
        cmd = [t, "-T", title, "-e"] + argv
    try:
        p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True, env=clean_env())
    except OSError as e:
        return False, f"couldn't start {t}: {e}"
    try:
        if p.wait(0.6):                              # it gave up at once
            return False, f"{t} closed straight away with an error (code {p.returncode})"
    except subprocess.TimeoutExpired:
        pass
    return True, "opened"


OPENING = 30                     # seconds a session counts as "being opened" by someone else


def open_session(s, use_tmux=None, tab_tmux=True, fork=False, message=""):
    """Reopen one conversation in its own folder with Remote Control on.

    tab_tmux (default): a terminal tab running tmux, holding Claude. It looks
    and behaves like a plain tab (closing it ends the session), but because
    tmux holds the terminal, this tool can later type /remote-control into it
    to switch the phone connection on or off.
    use_tmux: no tab at all, just a background tmux window (no screen / SSH).
    Returns (ok, message)."""
    if not SESSION_ID.match(s.get("id", "")):
        return False, "not a valid session id"
    if not fork:
        if s["id"] in live_sessions():
            return False, "it is open already"
        mark = os.path.join(STATE, f"opening-{s['id']}")
        try:                                         # one opener at a time, whichever window or phone
            os.makedirs(STATE, exist_ok=True)
            if time.time() - os.path.getmtime(mark) < OPENING:
                return False, "it is being opened already: it appears in a few seconds"
        except OSError:
            pass
        try:
            fd = os.open(mark, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
            os.close(fd)
            os.utime(mark)
        except OSError:
            pass
    if s.get("agent", "claude") == "claude" and no_claude():
        return False, no_claude()
    if s.get("agent", "claude") != "claude":
        from . import agents
        if fork:
            return False, agents.claude_only(s, "Fork")
        argv, problem = agents.command(s["agent"], s["real"], message)
        if problem:
            return False, problem
        cwd = s.get("cwd") or HOME
        if not os.path.isdir(cwd):
            return False, f"folder not found: {cwd} (is that drive plugged in?)"
        return _launch(shlex.join(argv), s["title"], cwd, s["id"][:8], use_tmux, tab_tmux)
    if s.get("in_archive"):
        ok, msg = unarchive_files(s["id"])
        if not ok:
            return False, "couldn't bring it back from the archive: " + msg
    cwd = s.get("cwd") or HOME
    if not os.path.isdir(cwd):
        return False, f"folder not found: {cwd} (is that drive plugged in?)"
    name = rc_name(("Fork of " if fork else "") + s["title"])
    claude = (f"{shlex.quote(CLAUDE)} --resume {shlex.quote(s['id'])}" + (" --fork-session" if fork else "")
              + (f" {shlex.quote('--remote-control=' + name)}" if CFG.get("remote_control", True) else "")
              + (f" -- {shlex.quote(message)}" if message else ""))
    tag = s["id"][:8] + ("-fork" if fork else "")
    return _launch(claude, s["title"], cwd, tag, use_tmux, tab_tmux)


def _launch(claude, title, cwd, tag, use_tmux=None, tab_tmux=True):
    """Run a claude command line in cwd: in its own terminal window held by tmux
    (default), in a background tmux window (no screen), or in a plain window.
    Returns (ok, message)."""
    if use_tmux is None:
        use_tmux = not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY")
    if use_tmux:
        if subprocess.run(["tmux", "has-session", "-t", TMUX_SESSION],
                          capture_output=True).returncode != 0:
            r = subprocess.run(["tmux", "new-session", "-d", "-s", TMUX_SESSION,
                                "-n", "sb-" + tag, "-c", tmux_safe(cwd), claude],
                               capture_output=True, text=True)
        else:
            r = subprocess.run(["tmux", "new-window", "-t", TMUX_SESSION,
                                "-n", "sb-" + tag, "-c", tmux_safe(cwd), claude],
                               capture_output=True, text=True)
        if r.returncode:
            return False, "tmux couldn't open it: " + ((r.stderr or "").strip()[:120] or "no reason given")
        return True, f"opened in tmux session '{TMUX_SESSION}'"
    # The tab stays open after Claude exits, so an error message stays readable.
    script = (f"{claude}; echo; echo '[Claude has exited. Close this tab when done.]'; "
              f"exec bash")
    if tab_tmux:
        # A new name each time: after Claude exits its window stays open (so you can
        # read any message), and reopening must not collide with that old name.
        name = "sb-" + tag + "-" + format(int(time.time() * 1000) % 0xFFFFFF, "x")
        # Inside the session: no tmux status bar (looks like a normal tab), mouse
        # wheel scrolls, and closing the tab ends the session as it always did.
        setup = ("tmux set-option status off \\; set-option mouse on \\; "
                 "set-option destroy-unattached on \\; set-option set-titles on \\; "
                 "set-option set-titles-string '#{pane_title}' >/dev/null 2>&1; ")
        argv = ["tmux", "start-server", ";", "set-option", "-g", "history-limit", "50000",
                ";", "new-session", "-s", tmux_safe(name), "-c", tmux_safe(cwd),
                "bash", "-c", setup + script]
    else:
        argv = ["bash", "-c", script]
    ok, msg = run_in_terminal(title[:40], cwd, argv)
    if not ok:
        return False, msg
    return True, "opened in its own window" + (" (tmux)" if tab_tmux else "")


# ---- starting a new session ---------------------------------------------------------
#
# The New session wizard collects choices into a dict; build_command turns them into
# a claude command line (every value checked and shell-quoted) and start_session
# runs it like any other session: own window, tmux, Remote Control if chosen.

MODELS = ["opus", "sonnet", "haiku", "fable"]          # Claude Code's model aliases
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
PERMISSIONS = ["manual", "plan", "acceptEdits", "auto", "dontAsk", "bypassPermissions"]
PRESETS = os.path.join(STATE, "presets.json")
_SAFE_NAME = re.compile(r"^[A-Za-z0-9._:/\[\]@+-]{1,120}$")


def build_command(o):
    """The claude command for wizard options o. Returns (argv list, problem or "")."""
    cwd = os.path.expanduser(o.get("cwd") or "")
    if not cwd or not os.path.isdir(cwd):
        return None, "choose a folder that exists"
    if (o.get("tool") or "claude") != "claude":
        from . import agents
        if o["tool"] not in agents.SOURCES:
            return None, "unknown tool"
        m = (o.get("model") or "").strip()
        m = "" if m in MODELS else m                  # opus, sonnet... are Claude's own names
        if m and not _SAFE_NAME.match(m):
            return None, "the model name has characters a model name can't have"
        return agents.command(o["tool"], "", (o.get("message") or "").strip(), m)
    argv = [CLAUDE]
    name = (o.get("name") or "").strip()
    if name:
        argv += ["--name", name.lstrip("-").strip()[:120] or "session"]
    model = (o.get("model") or "").strip()
    if model:
        if not _SAFE_NAME.match(model):
            return None, "the model name has characters a model name can't have"
        argv += ["--model", model]
    if o.get("effort"):
        if o["effort"] not in EFFORTS:
            return None, "unknown effort level"
        argv += ["--effort", o["effort"]]
    if o.get("permission"):
        if o["permission"] not in PERMISSIONS:
            return None, "unknown permission mode"
        argv += ["--permission-mode", o["permission"]]
    for d in o.get("add_dirs") or []:
        d = os.path.expanduser(d)
        if not os.path.isdir(d):
            return None, f"extra folder not found: {d}"
        argv += ["--add-dir", d]
    if o.get("worktree"):
        wt = (o.get("worktree_name") or "").strip()
        if wt and not _SAFE_NAME.match(wt):
            return None, "the worktree name can only use letters, numbers, - _ ."
        argv += ["--worktree"] + ([wt] if wt else [])
    if o.get("chrome"):
        argv += ["--chrome"]
    agent = (o.get("agent") or "").strip()
    if agent:
        if not _SAFE_NAME.match(agent):
            return None, "the agent name can only use letters, numbers, - _ . :"
        argv += ["--agent", agent]
    extra = (o.get("append_prompt") or "").strip()
    if extra:
        argv += ["--append-system-prompt", extra]
    if o.get("remote", CFG.get("remote_control", True)):
        # one word: as two, a name beginning with "-" would be read as another option
        argv += ["--remote-control=" + rc_name(name or os.path.basename(cwd.rstrip("/")) or "new")]
    msg = (o.get("message") or "").strip()
    if o.get("ultracode"):
        if not msg:
            return None, "ultracode works through the first message: write one in Extras"
        if not msg.lower().startswith("ultracode"):
            msg = "ultracode " + msg
    if msg:
        argv += ["--", msg]            # "--": the message is never read as an option
    return argv, ""


def remote_default():
    """Your setting: open sessions so that your phone can reach them too?"""
    return bool(CFG.get("remote_control", True))


def start_session(o, use_tmux=None):
    """Start a brand-new Claude Code session from wizard options. Returns (ok, msg)."""
    if (o.get("tool") or "claude") == "claude" and no_claude():
        return False, no_claude()
    argv, problem = build_command(o)
    if problem:
        return False, problem
    cwd = os.path.expanduser(o["cwd"])
    title = (o.get("name") or "").strip() or os.path.basename(cwd.rstrip("/")) or "new session"
    tag = "new-" + format(int(time.time()) % 0xFFFFF, "x")
    return _launch(shlex.join(argv), title, cwd, tag, use_tmux)


def recent_folders(sessions, n=14):
    """Folders you've recently worked in, newest first (only ones that exist)."""
    out, seen = [], set()
    for s in sorted(sessions, key=lambda x: x["mtime"], reverse=True):
        c = s.get("cwd")
        if c and c not in seen and os.path.isdir(c):
            seen.add(c)
            out.append(c)
        if len(out) >= n:
            break
    return out


def load_presets():
    try:
        with open(PRESETS) as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_preset(name, o):
    os.makedirs(STATE, exist_ok=True)
    with open(PRESETS + ".lock", "w") as lk:         # two windows: one after the other
        fcntl.flock(lk, fcntl.LOCK_EX)
        _save_preset(name, o)


def _save_preset(name, o):
    p = load_presets()
    p[name] = dict(o)
    for v in p.values():                             # first messages can hold private things
        if isinstance(v, dict):
            v.pop("message", None)
    atomic_write(PRESETS, json.dumps(p, indent=1))


# ---- bringing a running session's window to the front ---------------------------
#
# Claude Code titles its terminal window with the session's name, after a status
# mark (✳ idle, ◐ working...). So: list every window with wmctrl, strip the mark,
# match the name, and ask the window manager to raise that window (wmctrl -a is
# a polite request, the same one a taskbar click makes).

def _windows():
    out = []
    try:
        r = subprocess.run(["wmctrl", "-l"], capture_output=True, text=True).stdout
    except OSError:
        return out                                   # not installed (not needed on Wayland)
    for line in r.splitlines():
        p = line.split(None, 3)
        if len(p) == 4 and p[1] != "-1":
            out.append((p[0], re.sub(r"^\W+", "", p[3]).strip()))
    return out


def focus_session(s, lv):
    if not lv:
        return False, "it isn't running any more"
    names = {n.strip() for n in (s.get("title", ""), s.get("title", "")[:40],
                                 lv.get("name", "")) if n and len(n.strip()) >= 3}
    wins = [(wid, t) for wid, t in _windows() if t != "Musterpoint"]
    hits = [wid for wid, t in wins if t in names]
    if not hits:   # titles can be cut short, or carry extra words after the name
        hits = [wid for wid, t in wins
                if any(len(n) >= 12 and (t.startswith(n) or n.startswith(t) and len(t) >= 12)
                       for n in names)]
    if len(hits) == 1:
        subprocess.run(["wmctrl", "-i", "-a", hits[0]])
        return True, "brought to the front"
    if len(hits) > 1:
        subprocess.run(["wmctrl", "-i", "-a", hits[0]])
        return True, f"{len(hits)} windows share that name; raised the first"
    # No window, but held by tmux with nobody watching (a detached session):
    # open a window onto it. Closing that window only detaches; it keeps running.
    tsess = lv.get("tmux", "").split(":", 1)[0]
    if tsess:
        clients = subprocess.run(["tmux", "list-clients", "-t", tsess], capture_output=True,
                                 text=True).stdout.strip()
        if not clients:
            where = lv["tmux"] if ":" in lv["tmux"] else tsess       # its own window, not just any
            run_in_terminal((s.get("title") or tsess)[:40], HOME, ["tmux", "attach", "-t", where])
            return True, ("it was running in the background with no window; opened one "
                          "(closing it just hides it again, the session keeps running)")
    if wayland():
        return False, ("on Wayland, Musterpoint can't bring other windows to the front. Look for: "
                       + (s.get("title") or "")[:50])
    return False, ("couldn't find its window (it may be a background tab in another "
                   "window, or renamed). Look for: " + (s.get("title") or "")[:50])


# ---- switching Remote Control on/off in a running session ------------------------
#
# Only possible for sessions running inside tmux, because tmux can type into
# them. Safety: we only type when the session is not busy AND its input box is
# on screen and empty, so we can never answer a permission question or add to
# something half-typed. Every change is checked against Claude's own record.

def _pane(lv):
    t = lv.get("tmux", "")
    return t.rsplit(".", 1)[-1] if "%" in t else t


def _inside(pid, top):
    """Is process pid the process top, or started (at any depth) by it?"""
    for _ in range(40):
        if pid == top:
            return True
        if pid <= 1:
            return False
        try:
            with open(f"/proc/{pid}/stat") as fh:
                pid = int(fh.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return False
    return False


def _owns(pane, pid):
    """Does this terminal really belong to process pid? (Another tmux can use the same number.)"""
    q = subprocess.run(["tmux", "display-message", "-p", "-t", pane, "#{pane_pid}"],
                       capture_output=True, text=True).stdout.strip()
    return q.isdigit() and _inside(pid, int(q))


def _screen(pane):
    return subprocess.run(["tmux", "capture-pane", "-p", "-t", pane],
                          capture_output=True, text=True).stdout


def _input_box(text):
    """What is in the input box at the bottom of a Claude screen: from its last prompt sign
    to the line below it. A long message shows only its last lines, under a rule such as
    "─── ↑ 3 more ───", and its prompt sign has scrolled out of sight: then the box starts
    below that rule."""
    lines = text.splitlines()
    at = [i for i, l in enumerate(lines) if l.startswith("❯")]
    more = [i for i, l in enumerate(lines) if l.startswith("─") and "↑" in l and "more" in l]
    if more and (not at or more[-1] > at[-1]):
        out = []
        start = more[-1]
    elif at:
        out = [lines[at[-1]][1:]]
        start = at[-1]
    else:
        return ""
    for l in lines[start + 1:]:
        if l.startswith("─"):
            break
        out.append(l)
    return "\n".join(out)


def _input_box_empty(text):
    lines = [l.rstrip() for l in text.splitlines()]
    while lines and not lines[-1].strip():
        lines.pop()
    idx = [i for i, l in enumerate(lines) if l.startswith("❯")]
    if not idx:
        return False
    i = idx[-1]
    below = lines[i + 1:i + 2]
    if any(l.startswith("─") and "↑" in l and "more" in l for l in lines[i + 1:]):
        return False                                  # a long message, its start out of sight
    return (len(lines) - i <= 6 and lines[i].replace("\xa0", " ").strip() == "❯"
            and bool(below) and below[0].startswith("─"))


SGR = re.compile(r"\x1b\[[0-9;:]*m")
FAINT = re.compile(r"\x1b\[2m.*?(?:\x1b\[(?:0|22)?m|$)")


def _without_hint(text):
    """The screen as plain text, minus the faint hint Claude shows in an empty box
    (Try "fix lint errors"). What you type yourself is never faint."""
    out = []
    for l in text.splitlines():
        if SGR.sub("", l).startswith("❯"):
            l = FAINT.sub("", l)
        out.append(SGR.sub("", l))
    return "\n".join(out)


def _box_empty(pane):
    """Is this session's input box empty and ready for typing?"""
    r = subprocess.run(["tmux", "capture-pane", "-e", "-p", "-t", pane],
                       capture_output=True, text=True)
    return r.returncode == 0 and _input_box_empty(_without_hint(r.stdout))


def _wait(cond, secs):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.5)
    return False


@contextlib.contextmanager
def pane_lock(pane):
    """Only one thing at a time is typed into a terminal, whichever window or thread does
    it. Yields False when something else is being typed now."""
    _private_dir(STATE)
    with open(os.path.join(STATE, "typing-" + re.sub(r"\W", "", pane) + ".lock"), "w") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True


def set_remote(sid, on):
    """Switch Remote Control on or off in a running session. Returns (ok, msg)."""
    pane = _pane(live_sessions().get(sid) or {})
    if not pane:
        return _set_remote(sid, on)
    with pane_lock(pane) as mine:
        if not mine:
            return False, "a message is being typed into it; try again in a moment"
        return _set_remote(sid, on)


def _set_remote(sid, on):
    lv = live_sessions().get(sid)
    if not lv:
        return False, "not open"
    if lv.get("kind") == "agent":
        return False, "the Claude app only shows Claude sessions"
    if lv["remote"] == on:
        return True, "already " + ("on" if on else "off")
    pane = _pane(lv)
    if not pane:
        return False, ("runs in a plain terminal tab, so this app can't type into it. "
                       "Type /remote-control in it yourself (sessions opened from this "
                       "app from now on can be switched)")
    if lv["status"] in WORKING:
        return False, "it is busy working; try again when it has finished"
    if not _owns(pane, lv["pid"]):
        return False, "its terminal belongs to something else; nothing typed"
    if not _box_empty(pane):
        return False, ("its input box isn't empty, or it is asking you something; "
                       "nothing typed")
    subprocess.run(["tmux", "send-keys", "-t", pane, "-l", "/remote-control"])
    time.sleep(1.0)
    subprocess.run(["tmux", "send-keys", "-t", pane, "Enter"])
    if on:
        ok = _wait(lambda: live_sessions().get(sid, {}).get("remote"), 20)
        return ok, "on — it shows in the Claude app" if ok else "didn't confirm; look at the tab"
    # Off: the command opens a menu; move the cursor to "Disconnect" and check
    # it is really there before pressing Enter.
    opts = ["Disconnect this session", "Show QR code", "Continue"]
    if not _wait(lambda: opts[0] in _screen(pane), 8):
        return False, "the Remote Control menu didn't appear; look at the tab"
    scr = _screen(pane).splitlines()
    cur = next((k for k, o in enumerate(opts)
                for l in scr if o in l and l.lstrip().startswith("❯")), None)
    if cur is None:
        subprocess.run(["tmux", "send-keys", "-t", pane, "Escape"])
        return False, "couldn't read the menu; closed it, nothing changed"
    for _ in range(cur):
        subprocess.run(["tmux", "send-keys", "-t", pane, "Up"])
        time.sleep(0.2)
    if not any(opts[0] in l and l.lstrip().startswith("❯") for l in _screen(pane).splitlines()):
        subprocess.run(["tmux", "send-keys", "-t", pane, "Escape"])
        return False, "cursor wasn't on Disconnect; closed the menu, nothing changed"
    subprocess.run(["tmux", "send-keys", "-t", pane, "Enter"])
    ok = _wait(lambda: not live_sessions().get(sid, {}).get("remote", True), 10)
    return ok, "off — removed from the Claude app" if ok else "didn't confirm; look at the tab"


# ---- moving a session to another folder ------------------------------------------

def rehome(s, new_cwd, live=None):
    """Make a session belong to another folder: move its files to the project
    folder Claude Code uses for new_cwd. Your own files are not touched.
    A moved session resumes there with its full memory and keeps saving in the
    new place. Returns (ok, message)."""
    if s.get("agent", "claude") != "claude":
        from . import agents
        return False, agents.claude_only(s, "Moving to another folder")
    live = live_sessions() if live is None else live
    if s["id"] in live:
        return False, "it is open right now; close it first"
    if s.get("in_archive"):
        return False, "it is in the archive; unarchive it first"
    new_cwd = os.path.realpath(os.path.expanduser(new_cwd))
    if not os.path.isdir(new_cwd):
        return False, f"no such folder: {new_cwd}"
    old_dir = os.path.dirname(s["path"])
    new_dir = os.path.join(PROJECTS, folder_key(new_cwd))
    def remember(where):
        """Record (or, with None, forget) where it belongs; returns what was there."""
        os.makedirs(STATE, exist_ok=True)
        with open(HOMES + ".lock", "w") as lk:       # two windows: one after the other
            fcntl.flock(lk, fcntl.LOCK_EX)
            homes = load_homes()
            was = homes.get(s["id"])
            if where is None:
                homes.pop(s["id"], None)
            else:
                homes[s["id"]] = where
            atomic_write(HOMES, json.dumps(homes, indent=1), safe=True)
            return was
    if old_dir == new_dir:                           # /a-b and /a/b share Claude's folder name
        if (s.get("cwd") or "") == new_cwd:
            return False, "already there"
        remember(new_cwd)
        return True, f"now belongs to {short_dir(new_cwd)}"

    moves = [(s["path"], os.path.join(new_dir, os.path.basename(s["path"])))]
    side = s["path"][:-len(".jsonl")]
    if os.path.isdir(side):
        moves.append((side, os.path.join(new_dir, os.path.basename(side))))
    if any(os.path.lexists(dst) for _src, dst in moves):
        return False, "a session with that id is already in the new folder; nothing moved"
    try:                                             # first: a crash after the move still finds it
        before = remember(new_cwd)
    except OSError as e:
        return False, f"couldn't move it ({_reason(e)}); nothing moved"
    done = []
    try:
        os.makedirs(new_dir, exist_ok=True)
        for src, dst in moves:
            n = len(done)
            _place(src, dst, lambda s=src, d=dst: done.append((s, d)))   # across drives: noted first
            if len(done) == n:
                done.append((src, dst))
    except OSError as e:
        stuck = []
        for src, dst in reversed(done):              # put everything back where it was
            try:
                if not os.path.lexists(dst):
                    continue                         # it never got there
                if os.path.lexists(src):             # its old copy was only partly removed
                    if not _within(src, dst):
                        raise OSError("the two copies differ")
                    _drop(src)
                _place(dst, src, lambda: None)
            except OSError:
                stuck.append(dst)
        if not stuck:                                 # all back where it was: so is its home
            remember(before)
        return False, f"couldn't move it ({_reason(e)}); " + (
            "everything was put back" if not stuck else "still in the new place: " + stuck[0])
    return True, f"now belongs to {short_dir(new_cwd)}"


# ---- the Bin --------------------------------------------------------------------
#
# Deleting moves every file Claude keeps for a session into the Bin, laid out
# exactly as it was under ~/.claude, so Restore is a move back. Anything in the
# Bin longer than BIN_DAYS is deleted for good the next time this tool runs.
# Left alone on purpose: ~/.claude/history.jsonl (the up-arrow list of things
# you typed, shared by all sessions) and the session's scratch folder in /tmp
# (emptied at every boot anyway).

CLAUDE_DIR = os.path.join(HOME, ".claude")
BIN = os.path.join(HOME, ".local", "share", "musterpoint", "bin")
ARCHIVE = os.path.expanduser(CFG.get("archive_dir") or
                             os.path.join(HOME, ".local", "share", "musterpoint", "archive"))
_private_dir(STATE)
_private_dir(BIN)
BIN_DAYS = 30
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def session_files(s):
    """Every path Claude keeps for one session (only those that exist)."""
    sid = s["id"]
    base = s["path"][:-len(".jsonl")]
    cands = [s["path"], base,
             os.path.join(CLAUDE_DIR, "file-history", sid),
             os.path.join(CLAUDE_DIR, "session-env", sid),
             os.path.join(CLAUDE_DIR, "tasks", sid),
             os.path.join(CLAUDE_DIR, "todos", sid + ".json")]
    return [p for p in cands if os.path.lexists(p)]


def du(path):
    total = 0
    for dp, _dn, fn in os.walk(path):
        for f in fn:
            try:
                total += os.lstat(os.path.join(dp, f)).st_size
            except OSError:
                pass
    return total


PART = ".switchboard-part"


def _drop(path):
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    elif os.path.lexists(path):
        os.unlink(path)


def _within(a, b):
    """Is everything in a also in b, byte for byte? (a file, a link or a folder)"""
    if os.path.islink(a) or os.path.islink(b):
        return os.path.islink(a) and os.path.islink(b) and os.readlink(a) == os.readlink(b)
    if os.path.isdir(a):
        return os.path.isdir(b) and all(
            _within(os.path.join(a, n), os.path.join(b, n)) if os.path.lexists(os.path.join(b, n))
            else False for n in os.listdir(a))
    return os.path.isfile(a) and os.path.isfile(b) and filecmp.cmp(a, b, shallow=False)


def _reason(e):
    """Why a move failed, in a few words."""
    if isinstance(e, shutil.Error):                  # several files failed: show the first
        try:
            return str(e.args[0][0][2])[:120]
        except (IndexError, TypeError):
            return "some files couldn't be copied"
    return e.strerror or str(e)[:120]


def _stamp(path):
    """Size and time of every file under path: any change shows."""
    if not os.path.isdir(path) or os.path.islink(path):
        st = os.lstat(path)
        return [(st.st_size, st.st_mtime_ns)]
    out = []
    for d, _s, fs in os.walk(path):
        for f in sorted(fs):
            try:
                st = os.lstat(os.path.join(d, f))
                out.append((os.path.relpath(os.path.join(d, f), path), st.st_size, st.st_mtime_ns))
            except OSError:
                out.append((f, None))
    return sorted(out)


def _place(src, target, placing):
    """Move src to target so that at every moment a complete copy exists in one of the
    two places. Across drives: copy beside the target, swap it in, then remove src.
    placing() is called just before target appears."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if os.path.lexists(target):
        raise FileExistsError(f"something already exists at {target}")
    try:
        os.rename(src, target)
        return
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
    part = target + PART
    _drop(part)                                      # a half copy from an earlier failure
    before = _stamp(src)
    try:
        if os.path.isdir(src) and not os.path.islink(src):
            shutil.copytree(src, part, symlinks=True)
        else:
            shutil.copy2(src, part, follow_symlinks=False)
        _sync_tree(part)                             # on the drive, not only in memory
        if _stamp(src) != before:                    # written to while it was copied (reopened?)
            raise OSError(errno.EBUSY, "it changed while it was being copied; nothing was removed")
        placing()
        os.rename(part, target)
        _sync(os.path.dirname(target))
    except BaseException:
        _drop(part)
        raise
    _drop(src)


def _belongs(rel):
    """May a session file live at ~/.claude/<rel>? Its top folder (projects, say) may be a
    link to another drive, but nothing may lead out of that."""
    parts = rel.split(os.sep)
    if os.path.isabs(rel) or len(parts) < 2 or any(p in ("", ".", "..") for p in parts):
        return False
    at = os.path.realpath(os.path.join(CLAUDE_DIR, rel))
    return any(at.startswith(os.path.realpath(b) + os.sep)
               for b in (CLAUDE_DIR, os.path.join(CLAUDE_DIR, parts[0])))


def _stash_now(s, root, live, what):
    """Move every file Claude keeps for session s into root/<id>/files/... (laid out
    as under ~/.claude) and record it in root/<id>/info.json. Returns (ok, message)."""
    live = live_sessions() if live is None else live
    if not UUID.match(s["id"]):
        return False, "not a session id"
    if s.get("agent", "claude") != "claude":
        from . import agents
        return False, agents.claude_only(s, f"Moving to the {what}")
    if s["id"] in live:
        return False, "it is open right now; close it first"
    if s.get("in_archive"):
        return False, "it is in the archive; unarchive it first"
    dest = os.path.join(root, s["id"])
    if not os.path.isfile(s["path"]):
        return False, "its conversation isn't where it was (moved elsewhere?): refresh the list and try again"
    if os.path.exists(dest):
        return False, f"already in the {what}"
    files = session_files(s)
    odd = [p for p in files if not _belongs(os.path.relpath(p, CLAUDE_DIR))]
    if odd:
        return False, (f"{short_dir(odd[0])} is reached through a link, so it couldn't be put back "
                       "later; nothing moved")
    info = {"id": s["id"], "title": s["title"], "cwd": s.get("cwd", ""),
            "deleted_at": time.time(), "size": sum(du(p) if os.path.isdir(p)
                                                   else os.lstat(p).st_size for p in files),
            # the whole list first: after a crash, nothing moved is missing from it
            "moved": [os.path.relpath(p, CLAUDE_DIR) for p in files]}
    record = lambda: atomic_write(os.path.join(dest, "info.json"), json.dumps(info, indent=1), safe=True)

    def placing(rel):
        info["placing"] = rel
        record()
    try:
        os.makedirs(os.path.join(dest, "files"))
        record()
        _sync(root)
    except OSError as e:                             # nothing has moved: leave nothing behind
        _clear_empty(dest)
        return False, f"couldn't move it ({_reason(e)}); nothing moved"
    try:
        for p in files:
            rel = os.path.relpath(p, CLAUDE_DIR)
            _place(p, os.path.join(dest, "files", rel), lambda rel=rel: placing(rel))
    except OSError as e:
        ok, msg = _unstash_now(s["id"], root, what)      # put back what had moved
        return False, f"couldn't move it ({_reason(e)}); " + (
            "everything was put back" if ok else f"and not all could be put back: {msg}")
    return True, f"{len(files)} items moved"


def _clear_empty(dest):
    """Remove a finished entry from the bottom up. A folder that still holds a file stays.
    Returns True when all of it is gone."""
    for d, _s, _f in os.walk(dest, topdown=False):
        if d == dest:
            try:
                os.unlink(os.path.join(dest, "info.json"))
            except OSError:
                pass
        try:
            os.rmdir(d)
        except OSError:
            return False
    return not os.path.exists(dest)


def _load_info(dest):
    """An entry's record, or None. If a power cut left it unreadable, it is made again from
    the files that are there."""
    try:
        with open(os.path.join(dest, "info.json")) as fh:
            info = json.load(fh)
        if isinstance(info, dict) and isinstance(info.get("moved"), list):
            return info
    except (OSError, ValueError):
        pass
    top, moved = os.path.join(dest, "files"), []
    for kind in sorted(os.listdir(top)) if os.path.isdir(top) else []:
        deep = 2 if kind == "projects" else 1        # projects/<folder>/<item>, tasks/<item>
        level = [kind]
        for _ in range(deep):
            level = [os.path.join(p, n) for p in level if os.path.isdir(os.path.join(top, p))
                     for n in sorted(os.listdir(os.path.join(top, p)))]
        moved += [p for p in level if not p.endswith(PART)]
    if not moved:
        return None
    sid = os.path.basename(dest)
    return {"id": sid, "title": "(recovered) " + sid[:8], "cwd": "", "deleted_at": time.time(),
            "size": du(top), "moved": moved, "partial": True}


@contextlib.contextmanager
def _store_lock(root, wait=False):
    """One change at a time in the Bin or archive, whichever window or helper makes it.
    Yields False if another is under way (and wait is False)."""
    os.makedirs(STATE, exist_ok=True)
    name = "bin" if root == BIN else "archive"
    with open(os.path.join(STATE, f"moving-{name}.lock"), "w") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except OSError:
            yield False
            return
        yield True


BUSY = "another move is under way: try again when it has finished"


def _stash(s, root, live, what):
    with _store_lock(root, wait=True) as mine:
        return _stash_now(s, root, live, what) if mine else (False, BUSY)


def _unstash(sid, root, what):
    with _store_lock(root) as mine:
        return _unstash_now(sid, root, what) if mine else (False, BUSY)


def _unstash_now(sid, root, what):
    """Move a session's files back from root/<id> to where they came from."""
    if not UUID.match(sid):
        return False, "not a session id"
    dest = os.path.join(root, sid)
    info = _load_info(dest)
    if info is None:
        return False, f"not in the {what}"
    for r in info.get("moved", []):
        if not isinstance(r, str) or not _belongs(r):
            return False, f"the {what} record points outside ~/.claude; nothing moved"
    here = lambda r: os.path.join(dest, "files", r)
    home = lambda r: os.path.join(CLAUDE_DIR, r)
    record = lambda: atomic_write(os.path.join(dest, "info.json"), json.dumps(info, indent=1), safe=True)
    was = info.get("placing")
    info["partial"] = True                           # never cleared away by itself from now on
    try:
        record()
        for r in info["moved"]:                      # half copies from an interrupted move
            _drop(here(r) + PART)
        if was in info["moved"] and os.path.lexists(here(was)) and os.path.lexists(home(was)):
            # A move stopped while its old copy was being removed, so one of the two may be
            # incomplete. Remove one only if the other holds every byte of it.
            if _within(here(was), home(was)):
                _drop(here(was))
            elif _within(home(was), here(was)):
                _drop(home(was))
    except OSError as e:
        return False, f"couldn't restore it ({_reason(e)}). Nothing is lost: its files are in {dest}"
    todo = [r for r in info["moved"] if os.path.lexists(here(r))]
    clash = [r for r in todo if os.path.lexists(home(r))]
    if clash:
        return False, (f"something already exists at ~/.claude/{clash[0]}; nothing moved. "
                       f"Both are kept: the other is in {dest}")

    def placing(rel):
        info["placing"] = rel
        record()
    for n, rel in enumerate(todo):
        try:
            _place(here(rel), home(rel), lambda rel=rel: placing(rel))
        except OSError as e:
            return False, (f"stopped after {n} of {len(todo)} items ({_reason(e)}). Nothing is "
                           "lost: fix that and restore again")
    if any(fs for _d, _s, fs in os.walk(os.path.join(dest, "files"))):
        return False, f"restored, but unlisted files are still in {dest}; they were kept"
    if not _clear_empty(dest):
        return False, f"restored, but something is still in {dest}; it was kept"
    return True, "moved back"


def move_to_bin(s, live=None):
    """Returns (ok, message)."""
    if s.get("in_archive"):
        if os.path.exists(os.path.join(BIN, s["id"])):
            return False, "already in the Bin"
        ok, msg = unarchive_files(s["id"])
        if not ok:
            return False, msg
        # it's back under ~/.claude now: point at its file there before binning
        rel = os.path.relpath(s["path"], os.path.join(ARCHIVE, s["id"], "files"))
        s = dict(s, in_archive=False, path=os.path.join(CLAUDE_DIR, rel))
    ok, msg = _stash(s, BIN, live, "Bin")
    return (ok, f"moved to the Bin ({msg}, restorable for {BIN_DAYS} days)") if ok else (ok, msg)


MARK = ".switchboard-archive"


def archive_missing():
    """Why the archive can't be used now, or "". An unplugged drive leaves an empty folder
    behind: sessions put there would be hidden when the drive comes back."""
    if not os.path.isabs(ARCHIVE):
        return "\"archive_dir\" must be a full path (beginning with / or ~)"
    mark = os.path.join(ARCHIVE, MARK)
    if not os.path.exists(mark):
        if load_state().get("archive_made") == ARCHIVE and not bin_names(ARCHIVE):
            return f"{short_dir(ARCHIVE)} isn't there (an unplugged drive?); nothing moved"
        try:
            _private_dir(ARCHIVE)
            atomic_write(mark, "Sessions archived by Musterpoint\n")
        except OSError as e:
            return f"couldn't use {short_dir(ARCHIVE)} ({_reason(e)}); nothing moved"
    if load_state().get("archive_made") != ARCHIVE:
        update_state(lambda st: st.__setitem__("archive_made", ARCHIVE))
    return ""


def bin_names(root):
    try:
        return [n for n in os.listdir(root) if UUID.match(n)]
    except OSError:
        return []


def archive_files(s, live=None):
    """Archive a session AND move its files out of ~/.claude into the archive folder,
    so it no longer shows in Claude's own /resume list. Reversible with unarchive."""
    bad = archive_missing()
    if bad:
        return False, bad
    ok, msg = _stash(s, ARCHIVE, live, "archive")
    if ok:
        update_state(lambda st: st["archived"].__contains__(s["id"])
                     or st["archived"].append(s["id"]))
        return True, f"archived, files moved to {short_dir(ARCHIVE)} ({msg})"
    return ok, msg


def unarchive_files(sid):
    """Bring an archived session's files back into ~/.claude (and unhide it)."""
    ok, msg = _unstash(sid, ARCHIVE, "archive")
    if ok:
        update_state(lambda st: st.__setitem__("archived", [x for x in st["archived"] if x != sid]))
    return ok, msg


def bin_items():
    out = []
    try:
        names = os.listdir(BIN)
    except OSError:
        return out
    for n in names:
        if not SESSION_ID.match(n):
            continue
        try:
            info = _load_info(os.path.join(BIN, n))
        except OSError:
            continue
        if info is None:
            continue
        info["id"] = n                                   # trust the folder name only
        num = lambda v, other: float(v) if isinstance(v, (int, float)) else other
        info["title"] = str(info.get("title") or n)
        info["size"] = num(info.get("size"), 0)
        info["deleted_at"] = num(info.get("deleted_at"), 0) or time.time()
        info["days_left"] = max(0, BIN_DAYS - (time.time() - info["deleted_at"]) / 86400)
        out.append(info)
    return sorted(out, key=lambda i: i["deleted_at"], reverse=True)


def restore(sid):
    """Move a session's files back from the Bin. Returns (ok, message)."""
    ok, msg = _unstash(sid, BIN, "Bin")
    return (True, "restored") if ok else (False, msg)


def delete_forever(sid):
    if not UUID.match(sid):
        return False, "not a session id"
    dest = os.path.join(BIN, sid)
    if not os.path.isdir(dest):
        return False, "not in the Bin"
    with _store_lock(BIN) as mine:
        if not mine:
            return False, BUSY
        try:
            shutil.rmtree(dest)
        except OSError as e:
            return False, f"couldn't delete all of it ({_reason(e)})"
    try:
        os.unlink(summary_path(sid))                 # its summary goes too
    except OSError:
        pass
    return True, "deleted for good"


def purge_old():
    """Delete for good anything in the Bin longer than BIN_DAYS. Returns count."""
    n = 0
    for i in bin_items():
        if i["days_left"] <= 0 and not i.get("partial"):      # a half-restored one is kept
            n += delete_forever(i["id"])[0]
    return n


# ---- presentation helpers ---------------------------------------------------------

def ago(ts):
    s = time.time() - ts
    if s < 3600:
        return f"{int(s // 60)} min ago"
    if s < 86400:
        return f"{int(s // 3600)} h ago"
    if s < 7 * 86400:
        d = int(s // 86400)
        return f"{d} day{'s' if d != 1 else ''} ago"
    return time.strftime("%d %b %Y", time.localtime(ts))


def short_dir(p):
    return "~" + p[len(HOME):] if p == HOME or p.startswith(HOME + "/") else p


def size_h(n):
    return f"{n / 1024 / 1024:.1f} MB" if n >= 1024 * 1024 else f"{max(1, n // 1024) if n else 0} KB"


def status_of(s, live):
    lv = live.get(s["id"])
    if lv:
        if lv["remote"]:
            return "● open now · 📱 on your phone"
        if lv.get("tmux"):
            return "● open now · not on phone (Phone on)"
        return "● open in a plain tab · type /remote-control there"
    if s.get("cwd") and not os.path.isdir(s["cwd"]):
        return "⚠ folder not found (drive unplugged?)"
    return ""


# ---- your own names, favourites, archive and groups ------------------------------------
#
# Kept in the app's own file, never in Claude's: ~/.local/state/musterpoint/state.json

STATE_FILE = os.path.join(STATE, "state.json")
GROUP_HINTS = dict(CFG["groups"])
GROUPS = list(GROUP_HINTS)


def _read_state(path):
    """(the state, "") or (None, "missing" | "bad")"""
    try:
        with open(path) as fh:
            st = json.load(fh)
        return (st, "") if isinstance(st, dict) else (None, "bad")
    except FileNotFoundError:
        return None, "missing"
    except (OSError, ValueError):
        return None, "bad"


def load_state():
    st, why = _read_state(STATE_FILE)
    if st is None:                                   # unreadable: the last good copy, if any
        st = _read_state(STATE_FILE + ".bak")[0] if why == "bad" else None
        st = st or {}
    for k, empty in (("names", {}), ("fav", []), ("archived", []), ("group", {}),
                     ("dismissed", {}), ("handovers", {}), ("claims", {}), ("lost", {}), ("family", {}),
                     ("alerts", {"needs": True, "finished": True})):
        if not isinstance(st.get(k), type(empty)):
            st[k] = empty
    st["claims"] = {k: c for k, c in st["claims"].items() if isinstance(c, dict) and isinstance(c.get("sid"), str)
                    and isinstance(c.get("item"), str) and isinstance(c.get("state"), str)}
    return st


def save_state(st):
    """Keep a copy of the last good one (at most hourly), and never write over a damaged
    one without putting it aside."""
    os.makedirs(STATE, exist_ok=True)
    good, why = _read_state(STATE_FILE)
    bak = STATE_FILE + ".bak"
    try:
        if why == "bad":
            os.replace(STATE_FILE, STATE_FILE + ".bad")
        elif good and (not os.path.exists(bak) or time.time() - os.path.getmtime(bak) > 3600):
            atomic_write(bak, json.dumps(good, indent=1), 0o600, safe=True)
    except OSError:
        pass
    atomic_write(STATE_FILE, json.dumps(st, indent=1), safe=True)


def update_state(fn):
    """Read, change, write, in one go. A lock stops the window and the background
    helper from overwriting each other's changes."""
    import fcntl
    os.makedirs(STATE, exist_ok=True)
    with open(STATE_FILE + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        st = load_state()
        fn(st)
        save_state(st)
    return st


def group_of(sid, st, summary=None):
    """Your own choice of group wins; otherwise the one the local model picked."""
    g = st["group"].get(sid)
    if g:
        return g
    if summary is None:
        summary = (_summary_rec(sid) or {}).get("summary", {})
    return summary.get("group") or ""


FILLER = re.compile(r"^\W*(none|n/?a|nothing|no (specific |further |outstanding |open |pending )?"
                    r"(questions?|decisions?|items?|actions?|tasks?)|there are no|nothing is "
                    r"(pending|waiting|outstanding)|no .*(pending|required|needed|waiting))\b",
                    re.IGNORECASE)


def real_items(items):
    """Drop the model's filler ("None", "No questions are pending" ...)."""
    return [x for x in (items if isinstance(items, list) else [])
            if isinstance(x, str) and x.strip() and not FILLER.search(x.strip())]


def waiting_items(s, st):
    """Unanswered questions / things only the user can do, from the session's
    summary, minus the ones already ticked off."""
    rec, _stale = cached_summary(s)
    if not rec:
        return []
    done = set(st["dismissed"].get(s["id"], []))
    done |= {c["item"] for c in st["claims"].values()
             if c["sid"] == s["id"] and c["state"] != "not_done"}
    return [x for x in real_items(rec["summary"].get("waiting_on_you")) if x not in done]


TODO_FILE = os.path.expanduser(CFG.get("todo_file") or "")


def add_to_todo(title, item):
    """Add one item to your to-do file (config "todo_file"), in a section for that
    session, newest at the top (after the file's first lines). Returns a message."""
    if not TODO_FILE:
        return "no to-do file set (\"todo_file\" in ~/.config/musterpoint/config.json)"
    from . import todo
    real = os.path.realpath(TODO_FILE)               # keep a symlinked file a symlink
    with todo._locked(real):                         # the same lock answers are written under
        try:
            with open(real, encoding="utf-8", errors="surrogateescape", newline="") as fh:
                raw = fh.read()
                was = os.fstat(fh.fileno())
            mode = was.st_mode & 0o7777
        except FileNotFoundError:
            raw, mode, was = "# To do\n\n", 0o600, None
        except OSError as e:
            return f"not saved: {e}"
        eol = "\r\n" if "\r\n" in raw else "\n"
        text = raw.replace("\r\n", "\n")
        if eol == "\r\n" and text.count("\n") != raw.count("\r\n"):
            return "not saved: the file mixes two kinds of line ending"
        item = " ".join(str(item).split())           # one line per item
        title = " ".join(str(title).split())
        head = f"## {title} (from Musterpoint)"
        line = f"- [ ] {item}"
        rows = text.split("\n")
        if head in rows:                              # the same words from another session are
            at = rows.index(head) + 1                 # another task
            end = next((n for n in range(at, len(rows)) if rows[n].startswith("## ")), len(rows))
            if line in rows[at:end]:
                return "already on your to-do list"
            rows.insert(rows.index(head) + 1, line)
        else:
            k = next((n for n, r in enumerate(rows) if r.startswith("## ")), len(rows))
            rows[k:k] = [head, line, ""]
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(real))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape",
                           newline="") as fh:
                fh.write(eol.join(rows))
            os.chmod(tmp, mode)
            try:
                now = os.stat(real)
            except FileNotFoundError:
                now = None
            same = (now is None) == (was is None) and (
                now is None or (now.st_mtime_ns, now.st_size) == (was.st_mtime_ns, was.st_size))
            if not same:                              # an editor saved it in between
                os.unlink(tmp)
                return "not saved: the file was edited at the same moment; try again"
            os.replace(tmp, real)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
    return "added to your to-do list"


# ---- summaries by the local model -----------------------------------------------------
#
# A local model (any OpenAI-compatible server: llama.cpp, Ollama, LM Studio) reads
# a trimmed copy of the conversation (what you typed and what Claude replied, no
# tool output) and writes: what it's about, what got done, what's still
# outstanding, what's waiting on you, a status and a topic group. Nothing leaves
# this machine. Summaries are saved, and redone only when the session has grown.

LLM_URL = os.environ.get("SB_LLM_URL") or CFG["llm_url"].rstrip("/")
LLM_MODEL = CFG.get("llm_model") or ""
# Optional: when nothing answers at LLM_URL, start our own llama-server with the
# configured model, and stop it after OWN_IDLE seconds unused.
try:
    OWN_PORT = int(CFG.get("own_server_port") or 8091)
except (TypeError, ValueError):
    OWN_PORT = 8091
OWN_URL = f"http://127.0.0.1:{OWN_PORT}"
OWN_BIN = os.path.expanduser(CFG.get("own_server_bin") or "")
OWN_MODEL = os.path.expanduser(CFG.get("own_server_model") or "")
OWN_DEVICE = "cpu" if str(CFG.get("own_server_device", "gpu")).lower() == "cpu" else "gpu"
OWN_PID = os.path.join(STATE, "llm.pid")
OWN_USED = os.path.join(STATE, "llm.last-used")
OWN_IDLE = 600
SUMMARY_DIR = os.path.join(STATE, "summaries")
DIGEST_CHARS = 28000          # fits the model's 12k-token memory with room to answer
SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {
        "about": {"type": "string"},
        "done": {"type": "array", "items": {"type": "string"}},
        "outstanding": {"type": "array", "items": {"type": "string"}},
        "waiting_on_you": {"type": "array", "items": {"type": "string"}},
        "status": {"type": "string",
                   "enum": ["finished", "in progress", "waiting on you", "stuck"]},
        "group": {"type": "string"},          # enum filled in from GROUPS below
    },
    "required": ["about", "done", "outstanding", "waiting_on_you", "status", "group"],
}
SUMMARY_SCHEMA["properties"]["group"]["enum"] = GROUPS
SUMMARY_PROMPT = """You summarise one Claude Code session for its owner, {user}.
Write plain English, no jargon. Read the conversation
(USER = what {user} typed, CLAUDE = what Claude replied) and return JSON:
- about: 2-3 sentences on what this session is for and where it got to.
- done: up to 5 short bullets of things actually finished.
- outstanding: up to 5 short bullets of work not finished yet (next steps,
  things Claude said it would do, open problems). Empty if none.
- waiting_on_you: up to 4 short bullets of questions or decisions Claude asked
  {user} that they haven't answered, or things only {user} can do. If there are none,
  return an EMPTY list: never write "none", "no questions" or similar.
- status: finished / in progress / waiting on you / stuck.
- group: the one topic that fits best, from this list: {groups}.
Only use what is in the conversation. Do not invent anything."""


def digest(path, budget=DIGEST_CHARS):
    """The conversation as plain text: the user's messages and Claude's replies,
    without tool calls or tool output, with keys and passwords hidden. Very long
    ones keep the start and the end."""
    from .redact import redact           # hidden before cutting, so no half key is left
    size = os.path.getsize(path)
    parts = []
    with open(path, "rb") as fh:
        spans = [(0, size)] if size < 24 * 1024 * 1024 else \
                [(0, 2 * 1024 * 1024), (size - 16 * 1024 * 1024, 16 * 1024 * 1024)]
        for start, length in spans:
            for e in _lines(fh, start, length):
                t = e.get("type")
                if t == "user":
                    txt = _prompt_text(e)
                    if txt:
                        parts.append("USER: " + redact(txt)[:700])
                elif t == "assistant":
                    c = (e.get("message") or {}).get("content") if isinstance(e.get("message"), dict) else None
                    if isinstance(c, list):
                        txt = " ".join(str(x.get("text") or "") for x in c if isinstance(x, dict)
                                       and x.get("type") == "text").strip()
                        if txt:
                            parts.append("CLAUDE: " + redact(txt)[:900])
    text = "\n\n".join(parts)
    if len(text) > budget:
        text = (text[:4000] + "\n\n[... the middle of the conversation is left out ...]\n\n"
                + text[-(budget - 4200):])
    return text


def _props(url):
    """Name of the model a server offers, or None if nothing answers there."""
    import urllib.request
    try:
        with urllib.request.urlopen(url + "/v1/models", timeout=3) as r:
            d = json.load(r)
        ids = [m.get("id", "") for m in d.get("data", [])]
        if LLM_MODEL and url == LLM_URL:
            return LLM_MODEL
        name = ids[0] if ids else "local model"
        return re.sub(r"\.gguf$", "", os.path.basename(name))
    except Exception:
        return None


def llm_info():
    """(ready?, model name or reason) — without starting anything."""
    for url in (LLM_URL, OWN_URL):
        name = _props(url)
        if name:
            return True, name
    if OWN_BIN and OWN_MODEL and os.path.exists(OWN_BIN) and os.path.exists(OWN_MODEL):
        return True, "local model (starts when needed)"
    return False, (f"no local model answering at {LLM_URL} (set \"llm_url\" in "
                   "~/.config/musterpoint/config.json)")


def ensure_llm(wait=120):
    """URL of a running local model: the configured server if it answers,
    otherwise our own llama-server (if configured), started now.
    Returns (url or None, model name or reason)."""
    for url in (LLM_URL, OWN_URL):
        name = _props(url)
        if name:
            if url == OWN_URL:
                open(OWN_USED, "w").close()
            return url, name
    if not (OWN_BIN and OWN_MODEL and os.path.exists(OWN_BIN) and os.path.exists(OWN_MODEL)):
        return None, (f"no local model answering at {LLM_URL} (set \"llm_url\" in "
                      "~/.config/musterpoint/config.json)")
    os.makedirs(STATE, exist_ok=True)
    import fcntl
    lock = open(os.path.join(STATE, "llm.start.lock"), "w")
    fcntl.flock(lock, fcntl.LOCK_EX)           # one starter at a time, across processes
    name = _props(OWN_URL)                     # someone may have started it meanwhile
    if name:
        lock.close()
        open(OWN_USED, "w").close()
        return OWN_URL, name
    log = open(os.path.join(STATE, "llm.log"), "ab")
    args = [OWN_BIN, "-m", OWN_MODEL, "--host", "127.0.0.1", "--port", str(OWN_PORT),
            "-c", "12288", "-fa", "on", "--jinja", "--reasoning-budget", "0",
            "--threads", str(max(2, (os.cpu_count() or 4) // 2))]
    env = dict(os.environ)
    if _device_now() == "cpu":
        # Normal memory only: no layers on the GPU, and hide every GPU from it.
        args += ["-ngl", "0"]
        env.update(CUDA_VISIBLE_DEVICES="", HIP_VISIBLE_DEVICES="", GGML_VK_VISIBLE_DEVICES="")
    # (GPU mode: no -ngl, so llama.cpp fits as many layers as the card has room for.)
    p = subprocess.Popen(args, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                         start_new_session=True, env=env)
    with open(OWN_PID, "w") as fh:
        fh.write(str(p.pid))
    open(OWN_USED, "w").close()
    try:
        if _wait(lambda: _props(OWN_URL) or p.poll() is not None, wait) and p.poll() is None:
            return OWN_URL, _props(OWN_URL)
        return None, "the local model didn't start (see ~/.local/state/musterpoint/llm.log)"
    finally:
        lock.close()


def _device_now():
    """The device setting as saved right now (the window may have changed it since
    this process started, e.g. in the background helper)."""
    global OWN_DEVICE
    from .config import CONFIG_FILE
    try:
        with open(CONFIG_FILE) as fh:
            d = json.load(fh).get("own_server_device", OWN_DEVICE)
        OWN_DEVICE = "cpu" if str(d).lower() == "cpu" else "gpu"
    except (OSError, ValueError):
        pass
    return OWN_DEVICE


def core_device():
    return OWN_DEVICE


def set_own_device(device):
    """Change where our own model server runs, and remember it in config.json."""
    global OWN_DEVICE
    from .config import CONFIG_FILE
    from . import config
    want = "cpu" if device == "cpu" else "gpu"
    bad = config.put("own_server_device", want)      # never writes over what it can't read
    if bad:
        return f"your settings file can't be read, so nothing was changed: {bad}"
    OWN_DEVICE = want
    return ""


def own_servers():
    """PIDs of llama-servers that are ours: our binary, our model, our port. Found by
    what they are, so one is never orphaned if the PID file goes missing."""
    found = []
    if not (OWN_BIN and OWN_MODEL):
        return found
    for e in os.listdir("/proc"):
        if not e.isdigit():
            continue
        try:
            with open(f"/proc/{e}/cmdline", "rb") as fh:
                parts = [x.decode(errors="replace") for x in fh.read().split(b"\0") if x]
        except OSError:
            continue
        if parts and os.path.basename(parts[0]) == "llama-server" and OWN_MODEL in parts \
                and "--port" in parts and str(OWN_PORT) in parts:
            found.append(int(e))
    return found


def stop_own_llm(pids=None):
    """Stop our model server(s) now. Returns how many were stopped."""
    n = 0
    for pid in pids if pids is not None else own_servers():
        try:
            os.kill(pid, signal.SIGTERM)
            n += 1
        except OSError:
            pass
    try:
        os.remove(OWN_PID)
    except OSError:
        pass
    return n


def stop_own_llm_if_idle(idle=OWN_IDLE):
    """Stop our own model copy once it has been unused for a while."""
    pids = own_servers()
    if not pids:
        return False
    try:
        last = os.path.getmtime(OWN_USED)
    except OSError:
        last = 0                              # no record of use: treat it as idle
    if time.time() - last >= idle:
        return stop_own_llm(pids) > 0
    return False


def summary_path(sid):
    return os.path.join(SUMMARY_DIR, sid + ".json")


def cached_summary(s):
    """(summary record or None, is it older than the session?)"""
    rec = _summary_rec(s["id"])
    if rec is None:
        return None, True
    # copies of other tools' chats can change without changing size
    return rec, rec.get("size") != s["size"] or bool(s.get("agent")) and rec.get("mtime") != s["mtime"]


def clean_summary(d):
    """A model's answer with every part the shape it should be, or None."""
    if not isinstance(d, dict):
        return None
    out = {}
    for k, v in d.items():
        kind = SUMMARY_SCHEMA["properties"].get(k, {}).get("type")
        if kind == "array":
            v = [v] if isinstance(v, str) else v if isinstance(v, list) else []
            out[k] = [_whole(x) for x in v if isinstance(x, str)]
        elif isinstance(v, str):
            out[k] = _whole(v)
    return out or None


def _summary_rec(sid):
    try:
        with open(summary_path(sid)) as fh:
            rec = json.load(fh)
        summary = clean_summary(rec["summary"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return dict(rec, summary=summary) if summary is not None else None


STOP = set("""a an and are as at be but by can did do does for from had has have how i if in into is it its
just me my of on or our so that the their them then there these they this to was we were what when where which
while who why will with you your about after again all also any because been being before both could each few
get got had him his how i'd i'm into like made make many more most much must need now off once only other out over
own same she should some such than thing things too under until very want way well what's which while would yes
one where we were was doing did session chat remember thinking time stuff something""".split())


def gist_terms(text, timeout=120):
    """Words and short phrases a conversation about this would contain, from your own description.
    Asks your local model; without one, uses the description's own important words.
    Returns (terms, how they were found)."""
    import urllib.request
    own = [w for w in re.findall(r"[\w'’-]+", text.lower()) if len(w) > 2 and w not in STOP]
    url, model = ensure_llm()
    if not url:
        return own[:15], "your own words (no local model to widen them)"
    body = {"messages": [
        {"role": "system", "content": "Someone half-remembers a past conversation with an AI coding assistant "
                                      "and describes it in their own words. List 12 to 20 search terms that such "
                                      "a conversation would really contain: the important words they used, "
                                      "other words for the same things, likely technical names, programs, file "
                                      "types and commands, and other spellings (joined, hyphenated, short forms). Single words or "
                                      "two-word phrases, lowercase. JSON: "
                                      "{\"terms\": [...]}"},
        {"role": "user", "content": text[:1500]}],
        "temperature": 0.2, "max_tokens": 300, **({"model": LLM_MODEL} if LLM_MODEL else {}),
        "response_format": {"type": "json_schema", "json_schema": {"name": "terms", "schema": {
            "type": "object", "properties": {"terms": {"type": "array", "items": {"type": "string"}}},
            "required": ["terms"]}}}}
    req = urllib.request.Request(url + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(json.load(r)["choices"][0]["message"]["content"])
        got = [str(t).strip().lower() for t in d.get("terms", []) if isinstance(t, str) and t.strip()]
    except Exception:
        return own[:15], "your own words (the local model didn't answer)"
    if url == OWN_URL:
        open(OWN_USED, "w").close()
    seen, out = set(), []
    for t in own + got:                              # your own words first, then the model's
        t = " ".join(re.findall(r"[\w'’-]+", t))[:40]
        if t and t not in seen and t not in STOP:
            seen.add(t)
            out.append(t)
    return out[:24], "your words, widened by your local model"


def missing_summary(s):
    """No summary yet (or one from before topic groups): worth making without being asked."""
    rec, _stale = cached_summary(s)
    return not (rec and rec["summary"].get("group"))


def update_by_itself():
    """Your setting: should old summaries be made again by themselves when a session moves on?"""
    return bool(load_state().get("auto_update_summaries", False))


def needs_summary(s):
    """True if a session has no summary, has grown since, or its summary predates
    topic groups (so it was never sorted)."""
    rec, stale = cached_summary(s)
    return stale or not (rec and rec["summary"].get("group"))


def summarise(s, timeout=600):
    """Ask the local model. Returns (ok, record or message). Can take a while:
    the model may be serving other requests too."""
    import urllib.request
    url, model = ensure_llm()
    if not url:
        return False, model
    try:
        text = digest(s["path"])
    except OSError:
        return False, "the session's file has gone (moved or binned)"
    if not text.strip():
        return False, "nothing to summarise (no messages found)"
    body = {
        "messages": [{"role": "system",
                      "content": SUMMARY_PROMPT.replace("{user}", USER).replace("{groups}", "; ".join(
                          f"{g} ({h})" for g, h in GROUP_HINTS.items()))},
                     {"role": "user", "content": f"Session title: {s['title']}\n"
                                                 f"Folder: {short_dir(s['cwd'])}\n\n{text}"}],
        "temperature": 0.2, "max_tokens": 900, **({"model": LLM_MODEL} if LLM_MODEL else {}),
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "summary", "schema": SUMMARY_SCHEMA}},
    }
    req = urllib.request.Request(url + "/v1/chat/completions",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.load(r)
        summary = clean_summary(json.loads(out["choices"][0]["message"]["content"]))
        if summary is None:
            raise ValueError("not a summary")
    except Exception as e:
        return False, f"the local model didn't answer properly ({str(e)[:80]})"
    if url == OWN_URL:
        open(OWN_USED, "w").close()
    rec = {"id": s["id"], "size": s["size"], "mtime": s["mtime"], "made_at": time.time(),
           "model": model, "seconds": round(time.time() - t0, 1),
           "digest_chars": len(text), "summary": summary}
    os.makedirs(SUMMARY_DIR, exist_ok=True)
    atomic_write(summary_path(s["id"]), json.dumps(rec, indent=1))
    return True, rec


# ---- the daily digest -------------------------------------------------------------------
#
# Each morning (or when you ask), the local model turns the summaries of every
# session active in the last 24 hours into one short briefing.

DIGEST_DIR = os.path.join(STATE, "digests")
DIGEST_SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "done": {"type": "array", "items": {"type": "string"}},
        "waiting_on_you": {"type": "array", "items": {"type": "string"}},
        "suggestions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["headline", "done", "waiting_on_you", "suggestions"],
}
DIGEST_PROMPT = """You write {user}'s daily briefing from summaries of their Claude Code
sessions over the last day. Plain English, no jargon, short. Return JSON:
- headline: one sentence on the day overall.
- done: up to 8 bullets of things finished, each starting with the session's short
  name in square brackets, e.g. "[Website] Fixed the login page".
- waiting_on_you: up to 8 bullets of decisions or tasks only {user} can do, same format.
  Empty list if none; never write "none".
- suggestions: up to 3 bullets on what would be most useful to do today.
Only use what is in the summaries. Do not invent anything."""


def digest_path(day=None):
    return os.path.join(DIGEST_DIR, (day or time.strftime("%Y-%m-%d")) + ".json")


def latest_digest():
    try:
        days = sorted(f for f in os.listdir(DIGEST_DIR) if f.endswith(".json"))
        with open(os.path.join(DIGEST_DIR, days[-1])) as fh:
            return json.load(fh)
    except (OSError, ValueError, IndexError):
        return None


def make_digest(sessions, hours=24, timeout=600):
    """Ask the local model for today's briefing. Returns (ok, record or message)."""
    import urllib.request
    cutoff = time.time() - hours * 3600
    recent = [s for s in sessions if s["mtime"] >= cutoff and not s.get("archived")
              and not is_small(s)]
    if not recent:
        return False, "no sessions were active in the last day"
    st = load_state()
    parts = []
    for s in sorted(recent, key=lambda x: x["mtime"], reverse=True)[:25]:
        rec, _ = cached_summary(s)
        if rec:
            sm = rec["summary"]
            parts.append(f"SESSION: {s['title']}\nAbout: {sm.get('about', '')}\n"
                         f"Done: {'; '.join(real_items(sm.get('done')))}\n"
                         f"Still to do: {'; '.join(real_items(sm.get('outstanding')))}\n"
                         f"Waiting on {USER}: {'; '.join(waiting_items(s, st))}")
        else:
            parts.append(f"SESSION: {s['title']}\nLast thing {USER} asked: {s.get('last_prompt', '')}")
    text = "\n\n".join(parts)[:DIGEST_CHARS]
    url, model = ensure_llm()
    if not url:
        return False, model
    body = {"messages": [{"role": "system", "content": DIGEST_PROMPT.replace("{user}", USER)},
                         {"role": "user", "content": text}],
            "temperature": 0.3, "max_tokens": 1200, **({"model": LLM_MODEL} if LLM_MODEL else {}),
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "digest", "schema": DIGEST_SCHEMA}}}
    req = urllib.request.Request(url + "/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = _whole(json.loads(json.load(r)["choices"][0]["message"]["content"]))
        if not isinstance(d, dict):
            raise ValueError("not a digest")
        d["headline"] = str(d.get("headline") or "")
    except Exception as e:
        return False, f"the local model didn't answer properly ({str(e)[:80]})"
    for k in ("done", "waiting_on_you", "suggestions"):
        d[k] = real_items(d.get(k))
    rec = {"day": time.strftime("%Y-%m-%d"), "made_at": time.time(), "model": model,
           "seconds": round(time.time() - t0, 1), "sessions": [s["id"] for s in recent],
           "digest": d}
    os.makedirs(DIGEST_DIR, exist_ok=True)
    atomic_write(digest_path(), json.dumps(rec, indent=1))
    if url == OWN_URL:
        open(OWN_USED, "w").close()
    return True, rec


# ---- reading a conversation -------------------------------------------------------------

def _tool_line(name, inp):
    """One plain line describing a tool call, e.g. 'Bash — list the drives'."""
    inp = inp if isinstance(inp, dict) else {}
    for key in ("description", "command", "file_path", "path", "url", "query", "pattern",
                "prompt", "skill", "subagent_type"):
        v = inp.get(key)
        if isinstance(v, str) and v.strip():
            from .redact import redact       # hidden before cutting
            return f"{name} — {redact(v).strip().splitlines()[0][:160]}"
    return name


def transcript(path):
    """The whole conversation (see entries)."""
    with open(path, "rb") as fh:
        return entries(fh)


def transcript_part(path, start, known=None):
    """(entries from byte start to the last complete line, where that line ends). known:
    ids of steps already shown, kept up to date, so a later result finds its step."""
    with open(path, "rb") as fh:
        fh.seek(start)
        data = fh.read()
    end = data.rfind(b"\n") + 1
    lines = data[:end].split(b"\n")
    return entries(lines, known), start + end


def entries(lines, known=None):
    """A conversation's lines as a list of entries:
       {"role": "user" | "claude" | "tool", "text", "ts", "tool", "input", "result"}
    Tool results are attached to the tool call they answer (trimmed)."""
    out, by_tool = [], {}
    for raw in lines:
        if b'"user"' not in raw and b'"assistant"' not in raw:
            continue
        e = record(raw)
        if e is None:
            continue
        ts = e.get("timestamp", "")
        ts = ts if isinstance(ts, str) else ""
        c = e["message"].get("content") if isinstance(e.get("message"), dict) else None
        if e.get("type") == "user":
            txt = _prompt_text(e)
            if txt:
                out.append({"role": "user", "text": txt, "ts": ts})
            elif isinstance(c, list):
                for x in c:
                    if isinstance(x, dict) and x.get("type") == "tool_result":
                        r = x.get("content")
                        if isinstance(r, list):
                            r = " ".join(str(y.get("text") or "") for y in r if isinstance(y, dict))
                        r = r if isinstance(r, str) else str(r or "")
                        t = by_tool.get(x.get("tool_use_id"))
                        if t is not None:
                            t["result"] = (r or "")[:1500]
                        elif known is not None and x.get("tool_use_id") in known:
                            out.append({"role": "result", "id": x["tool_use_id"], "ts": ts,
                                        "text": str(r or "")[:1500]})
        elif e.get("type") == "assistant" and isinstance(c, list):   # not "api-request" copies
            for x in c:
                if not isinstance(x, dict):
                    continue
                if x.get("type") == "text" and isinstance(x.get("text"), str) and x["text"].strip():
                    out.append({"role": "claude", "text": x["text"], "ts": ts})
                elif x.get("type") == "tool_use":
                    t = {"role": "tool", "tool": x.get("name", "tool"), "ts": ts,
                         "id": str(x.get("id") or ""),
                         "text": _tool_line(x.get("name", "tool"), x.get("input")),
                         "input": json.dumps(x.get("input", {}), indent=1)[:1500],
                         "result": ""}
                    by_tool[x.get("id")] = t
                    out.append(t)
    if known is not None:
        known.update(k for k in by_tool if k)
    return out


def export_markdown(s, dest):
    """Save the conversation as Markdown (your messages, Claude's replies, one line
    per tool step). Returns the path written."""
    from .agents import NAMES, agent_of
    who = NAMES[agent_of(s)]
    ent = transcript(s["path"])
    lines = [f"# {s['title']}", "",
             f"- Folder: `{s.get('cwd', '')}`", f"- Session: `{s['id']}`",
             f"- Last active: {time.strftime('%d %b %Y %H:%M', time.localtime(s['mtime']))}",
             f"- Exported by Musterpoint on {time.strftime('%d %b %Y %H:%M')}", ""]
    for e in ent:
        if e["role"] == "user":
            lines += ["## You", "", e["text"], ""]
        elif e["role"] == "claude":
            lines += [f"## {who}", "", e["text"], ""]
        else:
            lines += [f"> 🔧 {e['text']}", ""]
    atomic_write(dest, "\n".join(lines))            # a failed save never empties an older file
    return dest


# ---- pause, reboot, reopen ----------------------------------------------------------
#
# 1. Record the open sessions in a "reopen after boot" note, and make sure a
#    login autostart entry exists that reads it (it does nothing without a note).
# 2. Close each session cleanly: tmux ones get /exit typed in (when idle);
#    others get SIGTERM, the polite "please stop" signal. Claude writes each
#    message to disk as it happens, so only an unfinished reply could be lost.
# 3. Reboot. 4. At login the autostart entry waits for the sessions' folders
#    (external drives can mount a little after login), reopens them, deletes the note.

REOPEN_FLAG = os.environ.get("SB_REOPEN_FLAG") or os.path.join(STATE, "reopen-after-boot.json")
AUTOSTART = os.path.join(HOME, ".config", "autostart", "musterpoint-reopen.desktop")
AUTOSTART_TEXT = f"""[Desktop Entry]
Type=Application
Name=Musterpoint — reopen after reboot
Comment=Reopens Claude sessions paused by "Pause & reboot". Does nothing otherwise.
Exec="{SELF}" --autoreopen
Icon=musterpoint
Terminal=false
X-GNOME-Autostart-enabled=true
NoDisplay=true
"""
SCRATCH_WARN = 50 * 1024 * 1024


def scratch_of(sid):
    """Bytes in a session's /tmp scratch folder, which every boot wipes."""
    base = f"/tmp/claude-{os.getuid()}"
    total = 0
    try:
        for proj in os.listdir(base):
            d = os.path.join(base, proj, sid, "scratchpad")
            if os.path.isdir(d):
                total += du(d)
    except OSError:
        pass
    return total


def pause_plan(sessions=None):
    """Everything 'Pause & reboot' would touch, for the confirm screen."""
    by_id = {s["id"]: s for s in (sessions or all_sessions())}
    plan = []
    for sid, lv in sorted(live_sessions().items()):
        if lv["kind"] != "interactive" or not sid:
            continue
        s = by_id.get(sid, {})
        plan.append({"id": sid, "title": s.get("title") or lv["name"],
                     "cwd": s.get("cwd") or lv["cwd"], "status": lv["status"],
                     "tmux": lv.get("tmux", ""), "pid": lv["pid"],
                     "remote": lv["remote"], "scratch": scratch_of(sid)})
    return plan


def arm_reopen(plan):
    os.makedirs(STATE, exist_ok=True)
    rec = {"created": time.time(), "boot": boot_id(),
           "sessions": [{"id": p["id"], "title": p["title"], "cwd": p["cwd"]} for p in plan]}
    atomic_write(REOPEN_FLAG, json.dumps(rec, indent=1))
    os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
    try:
        with open(AUTOSTART) as fh:
            same = fh.read() == AUTOSTART_TEXT
    except OSError:
        same = False
    if not same:
        with open(AUTOSTART, "w") as fh:
            fh.write(AUTOSTART_TEXT)
    return rec


def disarm_reopen():
    try:
        os.remove(REOPEN_FLAG)
    except OSError:
        pass


def _alive(pid):
    try:
        with open(f"/proc/{pid}/stat") as fh:
            return fh.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


def close_session(p):
    """Close one running session cleanly. Returns (ok, message)."""
    expect_closed()
    pid = p["pid"]
    how = ""
    pane = p["tmux"].rsplit(".", 1)[-1] if "%" in p["tmux"] else ""
    typed = False
    if pane and p["status"] not in WORKING and _owns(pane, pid):
        with pane_lock(pane) as mine:
            if mine and _box_empty(pane):
                subprocess.run(["tmux", "send-keys", "-t", pane, "-l", "/exit"])
                typed = _wait(lambda: "/exit" in _input_box(_screen(pane)), 3)
                if typed:
                    subprocess.run(["tmux", "send-keys", "-t", pane, "Enter"])
    if typed:
        how = "typed /exit"
        if _wait(lambda: not _alive(pid), 10):
            return True, "closed (" + how + ")"
    try:
        os.kill(pid, signal.SIGTERM)
        how = (how + ", then " if how else "") + "sent SIGTERM"
    except ProcessLookupError:
        return True, "already closed"
    if _wait(lambda: not _alive(pid), 10):
        return True, "closed (" + how + ")"
    return False, "still running after 10 s; the reboot will stop it"


def can_reboot():
    if CFG.get("demo"):
        return "no"                                  # the demo never restarts a real computer
    try:
        r = subprocess.run(["busctl", "call", "org.freedesktop.login1", "/org/freedesktop/login1",
                            "org.freedesktop.login1.Manager", "CanReboot"],
                           capture_output=True, text=True).stdout
    except OSError:
        return "unknown"
    return r.split('"')[1] if '"' in r else "unknown"


def do_reboot():
    """Reboot now if allowed without a password; otherwise ask the desktop to show
    its own restart dialog (needed when someone else is logged in, e.g. over SSH)."""
    if CFG.get("demo"):
        return "This is the demo: nothing was restarted."
    if can_reboot() == "yes":
        subprocess.Popen(["systemctl", "reboot"])
        return "rebooting"
    for cmd in (["cinnamon-session-quit", "--reboot"], ["gnome-session-quit", "--reboot"],
                ["mate-session-save", "--shutdown-dialog"], ["xfce4-session-logout", "--reboot"],
                ["qdbus", "org.kde.LogoutPrompt", "/LogoutPrompt", "promptReboot"]):
        if shutil.which(cmd[0]):
            subprocess.Popen(cmd)
            return "asked the desktop to show its restart dialog"
    return "couldn't reboot without a password: please restart from your desktop's menu"


def autoreopen(dry=False, wait_secs=180):
    """Run at login. Reopen sessions paused by 'Pause & reboot', once."""
    try:
        with open(REOPEN_FLAG) as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        return "nothing to reopen"
    if not isinstance(rec, dict):
        return "nothing to reopen"
    rec["sessions"] = [x for x in rec.get("sessions") or [] if isinstance(x, dict)
                       and isinstance(x.get("id"), str) and isinstance(x.get("cwd", ""), str)]
    for x in rec["sessions"]:
        x.setdefault("cwd", HOME)
        x.setdefault("title", x["id"][:8])
    if this_boot(rec.get("boot")) and not dry:
        return "same boot as the pause (no reboot happened); left the note in place"
    want = [x for x in rec["sessions"] if x["id"] not in live_sessions()]
    # External drives can mount a little after login: give them time.
    _wait(lambda: all(os.path.isdir(x["cwd"]) for x in want), 0 if dry else wait_secs)
    by_id = {s["id"]: s for s in all_sessions()}
    report = []
    for x in want:
        s = by_id.get(x["id"])
        if not s:
            report.append(f"✗ {x['title'][:50]} — no longer on disk")
            continue
        if dry:
            report.append(f"would open: {s['title'][:50]} in {short_dir(s['cwd'])}"
                          f"{'' if os.path.isdir(s['cwd']) else '  (folder missing now)'}")
            continue
        ok, msg = open_session(s)
        report.append(f"{'✓' if ok else '✗'} {s['title'][:50]} — {msg}")
        time.sleep(1.0)
    if not dry:
        left = [x for x, r in zip([x for x in want], report) if r.startswith("✗") and x["id"] in by_id]
        if left:                                      # keep the rest, so the banner can offer them
            atomic_write(PREV_SET, json.dumps({"saved_at": rec.get("created", time.time()), "boot": rec.get("boot"),
                                               "sessions": left}, indent=1), safe=True)
        disarm_reopen()
        failed = [r for r in report if r.startswith("✗")]
        subprocess.run(["notify-send", "-i", ICON, "Musterpoint",
                        f"Reopened {len(report) - len(failed)} of {len(report)} sessions"
                        + (f"; {len(failed)} could not open" if failed else "")])
        if failed:   # show the window so the banner offers the rest
            subprocess.Popen([SELF],
                             start_new_session=True)
    return "\n".join(report) or "all were already open"
