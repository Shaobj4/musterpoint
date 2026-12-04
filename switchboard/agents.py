"""Other coding agents beside Claude Code: Codex, OpenCode, Goose, Qwen Code, Crush, Aider.

Their chats are read (never changed) and kept as small private copies in Claude's own
layout, with secrets hidden, so the list, search, reader and summaries work on them.
Each gets its own made-up id, so it can never be mistaken for a Claude session.
"""

import calendar
import fcntl
import glob
import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
import urllib.parse
import uuid

from . import core
from .redact import redact

NAMES = {"claude": "Claude", "codex": "Codex", "opencode": "OpenCode", "goose": "Goose",
         "qwen": "Qwen", "crush": "Crush", "aider": "Aider"}
DIR = os.path.join(core.STATE, "agents")
CODEX = os.environ.get("CODEX_HOME") or os.path.join(core.HOME, ".codex")
OPENCODE_DB = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(
    core.HOME, ".local", "share"), "opencode", "opencode.db")
_DATA = os.environ.get("XDG_DATA_HOME") or os.path.join(core.HOME, ".local", "share")
GOOSE_DB = os.path.join(_DATA, "goose", "sessions", "sessions.db")
QWEN = os.path.join(core.HOME, ".qwen", "projects")
CRUSH_LIST = os.path.join(_DATA, "crush", "projects.json")
AIDER_FILE = ".aider.chat.history.md"
FOLDERS = set()                   # your project folders, where Aider keeps its chats
SPACE = uuid.UUID("5f0c2f6e-6a52-4c0e-9d0b-7c1f5a3d2e10")
EVERY = 20                        # seconds between looks for changes
MAX_TEXT = 60_000
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,80}$")
SHAPE = 3                         # raise when what is copied changes
_last = [0.0]


def agent_of(s):
    return s.get("agent") or "claude"


def claude_only(s, what):
    """A refusal for agents that can't do this, or ""."""
    a = agent_of(s)
    return "" if a == "claude" else f"{what} works only with Claude sessions so far, not {NAMES[a]}"


def our_id(agent, real):
    return str(uuid.uuid5(SPACE, f"{agent}:{real}"))


def program(agent):
    """Where the agent's program is, or ""."""
    p = shutil.which(agent)
    if p:
        return p
    for c in (os.path.join(core.HOME, ".local", "bin", agent),
              os.path.join(core.HOME, "." + agent, "bin", agent)):
        if os.access(c, os.X_OK):
            return c
    return ""


def available():
    """Agents that can be started here, Claude first."""
    return ["claude"] + [a for a in NAMES if a != "claude" and program(a)]


def _iso(ms):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime((ms or 0) / 1000))


def _clip(t):
    return redact(t)[:MAX_TEXT]


def _user(text, ts, cwd):
    return {"type": "user", "timestamp": ts, "cwd": cwd, "message": {"role": "user",
                                                                   "content": _clip(text)}}


def _reply(text, ts, cwd, model=""):
    msg = {"role": "assistant", "content": [{"type": "text", "text": _clip(text)}]}
    if isinstance(model, str) and model:
        msg["model"] = model[:80]
    return {"type": "assistant", "timestamp": ts, "cwd": cwd, "message": msg}


def _tool(name, what, ts, cwd):
    return {"type": "assistant", "timestamp": ts, "cwd": cwd, "message": {
        "role": "assistant", "content": [{"type": "tool_use", "id": "", "name": str(name)[:40],
                                          "input": {"command": _clip(str(what))[:400]}}]}}


# ---- Codex: one .jsonl per chat --------------------------------------------------------

def _codex_meta(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            d = json.loads(fh.readline())
    except (OSError, ValueError):
        return None
    p = d.get("payload") if isinstance(d, dict) and d.get("type") == "session_meta" else None
    if not isinstance(p, dict):
        return None
    # helper threads Codex starts for itself are not chats of yours
    if isinstance(p.get("source"), dict) or p.get("parent_thread_id") or \
            p.get("thread_source") == "subagent":
        return None
    real = p.get("id") or p.get("session_id")
    return {"real": real, "cwd": p.get("cwd") or "", "start": p.get("timestamp") or ""} \
        if isinstance(real, str) and core.SESSION_ID.match(real) else None


def _codex_names():
    out = {}
    try:
        with open(os.path.join(CODEX, "session_index.jsonl"), encoding="utf-8",
                  errors="replace") as fh:
            for l in fh:
                try:
                    d = json.loads(l)
                    out[d["id"]] = d.get("thread_name") or ""
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        pass
    return out


def _codex_lines(path, meta, name):
    cwd, model = meta["cwd"], ""
    if name:
        yield {"type": "ai-title", "aiTitle": redact(name), "cwd": cwd}
    with open(path, encoding="utf-8", errors="replace") as fh:
        for l in fh:
            if '"response_item"' not in l and '"turn_context"' not in l:
                continue
            try:
                d = json.loads(l)
            except ValueError:
                continue
            p = d.get("payload") or {}
            ts = d.get("timestamp") or ""
            if d.get("type") == "turn_context" and isinstance(p, dict):
                model = p.get("model") or model
            if d.get("type") != "response_item" or not isinstance(p, dict):
                continue
            if p.get("type") == "message":
                text = "\n".join(x.get("text") or "" for x in p.get("content") or []
                                 if isinstance(x, dict)).strip()
                if not text:
                    continue
                if p.get("role") == "user":
                    # Codex adds its own notes as if you had typed them
                    if not (text.startswith("# AGENTS.md") or core.NOTES.match(text)):
                        yield _user(text, ts, cwd)
                elif p.get("role") == "assistant":
                    yield _reply(text, ts, cwd, model)
            elif p.get("type") in ("custom_tool_call", "function_call"):
                yield _tool(p.get("name") or "tool", p.get("input") or p.get("arguments") or "",
                            ts, cwd)


def _codex():
    """(real id, mark that changes when the chat does, time, lines maker)"""
    names, best = _codex_names(), {}
    for f in glob.glob(os.path.join(CODEX, "sessions", "**", "*.jsonl"), recursive=True):
        try:
            st = os.stat(f)
        except OSError:
            continue
        m = _codex_meta(f)
        if m and (m["real"] not in best or best[m["real"]][1].st_mtime < st.st_mtime):
            best[m["real"]] = (f, st, m)
    for real, (f, st, m) in best.items():
        n = names.get(real, "")
        yield real, [st.st_size, st.st_mtime, n], st.st_mtime, \
            (lambda f=f, m=m, n=n: _codex_lines(f, m, n))


# ---- OpenCode: one database ------------------------------------------------------------

def _opencode_lines(real, title, cwd):
    if title:
        yield {"type": "ai-title", "aiTitle": redact(title), "cwd": cwd}
    db = _db(OPENCODE_DB)
    try:
        rows = db.execute("SELECT type, data, time_created FROM session_message WHERE "
                          "session_id=? ORDER BY seq", (real,)).fetchall()
    finally:
        db.close()
    for kind, data, when in rows:
        try:
            d = json.loads(data)
        except (ValueError, TypeError):
            continue
        if not isinstance(d, dict):
            continue
        ts = _iso((d["time"].get("created") if isinstance(d.get("time"), dict) else 0) or when)
        if kind == "user" and isinstance(d.get("text"), str) and d["text"]:
            yield _user(d["text"], ts, cwd)
        elif kind == "assistant":
            for c in d.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "text" and (c.get("text") or "").strip():
                    yield _reply(c["text"], ts, cwd, (d.get("model") or {}).get("id")
                                 if isinstance(d.get("model"), dict) else "")
                elif isinstance(c, dict) and c.get("type") in ("tool", "tool-call", "tool_use"):
                    yield _tool(c.get("name") or c.get("tool") or "tool", c.get("title") or "", ts, cwd)
        elif kind == "shell" and d.get("command"):
            yield _tool("Shell", d["command"], ts, cwd)


def _opencode():
    if not os.path.isfile(OPENCODE_DB):
        return
    db = _db(OPENCODE_DB)
    try:
        rows = db.execute("SELECT id, title, directory, time_updated, time_created FROM session_v2 "
                          "WHERE parent_id IS NULL").fetchall()
        count = dict(db.execute("SELECT session_id, count(*) FROM session_message GROUP BY 1"))
    finally:
        db.close()
    for real, title, cwd, upd, made in rows:
        if not isinstance(real, str) or not SAFE_ID.match(real):
            continue
        yield real, [upd, count.get(real, 0), title], (upd or made or 0) / 1000, \
            (lambda real=real, t=title, c=cwd: _opencode_lines(real, t or "", c or ""))


# ---- Goose: one database -----------------------------------------------------------------

def _db(path):
    return sqlite3.connect(f"file:{urllib.parse.quote(path)}?mode=ro", uri=True, timeout=3)


def _when(v):
    """Seconds, from a number (seconds or milliseconds) or a date and time in UTC."""
    if isinstance(v, (int, float)):
        return v / 1000 if v > 1e11 else float(v)
    try:
        return float(calendar.timegm(time.strptime(str(v)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S")))
    except ValueError:
        return 0.0


def _goose_lines(real, title, cwd):
    if title and title != "working folder":
        yield {"type": "ai-title", "aiTitle": redact(title), "cwd": cwd}
    db = _db(GOOSE_DB)
    try:
        rows = db.execute("SELECT role, content_json, created_timestamp, metadata_json FROM messages "
                          "WHERE session_id=? ORDER BY id", (real,)).fetchall()
    finally:
        db.close()
    for role, content, when, meta in rows:
        try:
            parts, m = json.loads(content), json.loads(meta or "{}")
        except (ValueError, TypeError):
            continue
        if not isinstance(parts, list) or (isinstance(m, dict) and m.get("userVisible") is False):
            continue
        model = ((m.get("inference") or {}).get("requestedModel") or "") if isinstance(m, dict) else ""
        ts = _iso(_when(when) * 1000)
        for c in parts:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "text" and (c.get("text") or "").strip():
                yield _user(c["text"], ts, cwd) if role == "user" else _reply(c["text"], ts, cwd, model)
            elif c.get("type") == "toolRequest":
                v = ((c.get("toolCall") or {}).get("value") or {}) if isinstance(c.get("toolCall"), dict) else {}
                yield _tool(v.get("name") or "tool", json.dumps(v.get("arguments") or "")[:400], ts, cwd)


def _goose():
    if not os.path.isfile(GOOSE_DB):
        return
    db = _db(GOOSE_DB)
    try:
        rows = db.execute("SELECT id, name, working_dir, updated_at FROM sessions WHERE "
                          "parent_session_id IS NULL AND session_type='user'").fetchall()
        count = dict(db.execute("SELECT session_id, count(*) FROM messages GROUP BY 1"))
    finally:
        db.close()
    for real, name, cwd, upd in rows:
        if isinstance(real, str) and SAFE_ID.match(real):
            yield real, [str(upd), count.get(real, 0), name], _when(upd), \
                (lambda r=real, n=name or "", c=cwd or "": _goose_lines(r, n, c))


# ---- Qwen Code: one .jsonl per chat ------------------------------------------------------

def _qwen_lines(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        for l in fh:
            try:
                d = json.loads(l)
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get("type") not in ("user", "assistant"):
                continue
            msg = d.get("message") if isinstance(d.get("message"), dict) else {}
            cwd, ts = d.get("cwd") or "", d.get("timestamp") or ""
            for p in msg.get("parts") or []:
                if not isinstance(p, dict):
                    continue
                if isinstance(p.get("text"), str) and p["text"].strip() and not p.get("thought"):
                    if d["type"] == "user":
                        if d.get("provenance") in (None, "real_user"):
                            yield _user(p["text"], ts, cwd)
                    else:
                        yield _reply(p["text"], ts, cwd, os.path.basename(str(d.get("model") or "")))
                elif isinstance(p.get("functionCall"), dict):
                    f = p["functionCall"]
                    yield _tool(f.get("name") or "tool", json.dumps(f.get("args") or "")[:400], ts, cwd)


def _qwen():
    for f in glob.glob(os.path.join(QWEN, "*", "chats", "*.jsonl")):
        real = os.path.basename(f)[:-len(".jsonl")]
        try:
            st = os.stat(f)
        except OSError:
            continue
        if core.SESSION_ID.match(real):
            yield real, [st.st_size, st.st_mtime], st.st_mtime, (lambda f=f: _qwen_lines(f))


# ---- Crush: a database in each project ---------------------------------------------------

def _crush_lines(dbp, real, title, cwd):
    if title:
        yield {"type": "ai-title", "aiTitle": redact(title), "cwd": cwd}
    db = _db(dbp)
    try:
        rows = db.execute("SELECT role, parts, model, created_at FROM messages WHERE session_id=? "
                          "ORDER BY created_at, rowid", (real,)).fetchall()
    finally:
        db.close()
    for role, parts, model, when in rows:
        try:
            parts = json.loads(parts)
        except (ValueError, TypeError):
            continue
        ts = _iso(_when(when) * 1000)
        for p in parts if isinstance(parts, list) else []:
            d = p.get("data") if isinstance(p, dict) and isinstance(p.get("data"), dict) else {}
            if p and p.get("type") == "text" and (d.get("text") or "").strip():
                if role == "user":
                    yield _user(d["text"], ts, cwd)
                elif role == "assistant":
                    yield _reply(d["text"], ts, cwd, model or "")
            elif p and p.get("type") == "tool_call":
                yield _tool(d.get("name") or "tool", d.get("input") or "", ts, cwd)


def _crush():
    try:
        with open(CRUSH_LIST, encoding="utf-8") as fh:
            projects = json.load(fh).get("projects") or []
    except (OSError, ValueError, AttributeError):
        return
    for pr in projects:
        if not isinstance(pr, dict):
            continue
        cwd, dbp = pr.get("path") or "", os.path.join(pr.get("data_dir") or "", "crush.db")
        if not os.path.isfile(dbp):
            continue
        try:
            db = _db(dbp)
            try:
                rows = db.execute("SELECT id, title, updated_at, message_count FROM sessions WHERE "
                                  "parent_session_id IS NULL").fetchall()
            finally:
                db.close()
        except sqlite3.Error:
            continue                                  # one busy or damaged project: the others go on
        for real, title, upd, n in rows:
            if isinstance(real, str) and SAFE_ID.match(real):
                yield real, [str(upd), n, title], _when(upd), \
                    (lambda d=dbp, r=real, t=title or "", c=cwd: _crush_lines(d, r, t, c))


# ---- Aider: one text file in each project, holding every chat ------------------------------

def _aider_chats(text):
    """[(when it started, its text)]"""
    bits = re.split(r"(?m)^# aider chat started at (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)[ \t]*$", text)
    return list(zip(bits[1::2], bits[2::2]))


def _aider_lines(start, text, cwd):
    try:                                              # Aider writes its local time
        ts = _iso(time.mktime(time.strptime(start, "%Y-%m-%d %H:%M:%S")) * 1000)
    except (ValueError, OverflowError):
        ts = ""
    kind, buf = "", []

    def flush():
        t = "\n".join(buf).strip()
        if not t:
            return None
        return {"u": _user, "a": _reply}[kind](t, ts, cwd) if kind in "ua" and kind else \
            _tool("Aider", t, ts, cwd)
    for l in text.split("\n"):
        k, t = ("u", l[5:]) if l.startswith("#### ") else ("t", l[2:]) if l.startswith("> ") else ("a", l)
        if not l.strip() and kind:
            k, t = kind if kind != "u" else "a", l
        if k != kind:
            x = flush()
            if x and kind != "t":                    # its own notices are not part of the chat
                yield x
            kind, buf = k, []
        buf.append(t.rstrip())
    x = flush()
    if x and kind != "t":
        yield x


def _aider():
    for folder in sorted(FOLDERS):
        f = os.path.join(folder, AIDER_FILE)
        try:
            st = os.stat(f)
            if not os.path.isfile(f) or st.st_size > 60_000_000:
                continue
            with open(f, encoding="utf-8", errors="replace") as fh:
                chats = _aider_chats(fh.read())
        except OSError:
            continue
        for n, (start, text) in enumerate(chats):
            last = n == len(chats) - 1
            try:
                when = st.st_mtime if last else time.mktime(time.strptime(start, "%Y-%m-%d %H:%M:%S"))
            except (ValueError, OverflowError):
                when = st.st_mtime
            yield f"{f}#{start}#{n}", [len(text), hashlib.sha256(text.encode()).hexdigest()[:16]], when, \
                (lambda s=start, t=text, c=folder: _aider_lines(s, t, c))


def _aider_latest(real):
    """Is this chat still the newest in its folder?"""
    f = real.rsplit("#", 2)[0]
    try:
        with open(f, encoding="utf-8", errors="replace") as fh:
            chats = _aider_chats(fh.read())
    except OSError:
        return False
    return bool(chats) and real == f"{f}#{chats[-1][0]}#{len(chats) - 1}"


SOURCES = {"codex": _codex, "opencode": _opencode, "goose": _goose, "qwen": _qwen, "crush": _crush,
           "aider": _aider}


def sync(force=False):
    """Bring the private copies up to date. Quick when nothing changed."""
    if not force and time.time() - _last[0] < EVERY:
        return
    _last[0] = time.time()
    core._private_dir(core.STATE)
    core._private_dir(DIR)
    with open(os.path.join(DIR, "sync.lock"), "w") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return
        idx = index()
        for agent, src in SOURCES.items():
            try:
                found = list(src())
            except (OSError, sqlite3.Error, AttributeError, KeyError, TypeError, ValueError):
                continue                              # busy or changed shape: keep the old copies
            d = os.path.join(DIR, agent)
            core._private_dir(d)
            seen = set()
            for real, mark, when, lines in found:
                sid = our_id(agent, real)
                seen.add(sid)
                old = idx.get(sid)
                mark = [SHAPE] + mark                 # a new SHAPE makes every copy again once
                if old and old["mark"] == mark and os.path.exists(_copy(agent, sid)):
                    continue
                try:
                    text = "".join(json.dumps(x) + "\n" for x in lines())
                except (OSError, sqlite3.Error, AttributeError, KeyError, TypeError, ValueError):
                    continue                          # this one can't be read: go on with the rest
                if '"type": "user"' not in text:
                    continue                          # opened, but you never typed anything
                core.atomic_write(_copy(agent, sid), text, 0o600)
                os.utime(_copy(agent, sid), (when, when))
                idx[sid] = {"agent": agent, "real": real, "mark": mark}
            for sid in [k for k, v in idx.items() if v["agent"] == agent and k not in seen]:
                idx.pop(sid)                          # gone from the agent itself
                try:
                    os.unlink(_copy(agent, sid))
                except OSError:
                    pass
        core.atomic_write(os.path.join(DIR, "index.json"), json.dumps(idx), 0o600)


def _copy(agent, sid):
    return os.path.join(DIR, agent, sid + ".jsonl")


def index():
    try:
        with open(os.path.join(DIR, "index.json")) as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def places():
    """(agent, our id, real id, copy) for every chat."""
    for sid, v in index().items():
        if isinstance(v, dict) and isinstance(v.get("real"), str) and core.SESSION_ID.match(sid) \
                and v.get("agent") in SOURCES:
            yield v["agent"], sid, v["real"], _copy(v["agent"], sid)


def command(agent, real="", message="", model=""):
    """The command (a list) that resumes a chat, or starts one when real is empty."""
    p = program(agent)
    if not p:
        return None, f"{NAMES[agent]} isn't installed here"
    if agent == "codex":
        argv = [p] + (["resume", real] if real else []) + (["-m", model] if model else [])
        return argv + (["--", message] if message else []), ""
    if agent == "qwen":
        return [p] + (["--resume", real] if real else []) + (["--model", model] if model else []) + (
            ["--prompt-interactive", message] if message else []), ""
    if message:
        return None, f"{NAMES[agent]} can't be given a first message from here: type it when it opens"
    if agent == "goose":
        return [p, "session"] + (["--resume", "--session-id", real] if real else []), ""
    if agent == "crush":
        return [p] + (["--session", real] if real else []), ""
    if agent == "aider":                              # it can only go back to a folder's latest chat
        if real and not _aider_latest(real):
            return None, ("Aider can only reopen a folder's newest chat, and this is an older one. "
                          "You can read it here")
        return [p] + (["--restore-chat-history"] if real else []) + (["--model", model] if model else []), ""
    return [p] + (["--session", real] if real else []) + (["--model", model] if model else []), ""


def live():
    """{our id: info} for chats opened by id that are running now."""
    want = {real: (a, sid) for a, sid, real, _c in places()}
    out = {}
    if not want:
        return out
    for p in glob.glob("/proc/[0-9]*/cmdline"):
        try:
            args = [a.decode("utf-8", "replace") for a in open(p, "rb").read().split(b"\0")]
        except OSError:
            continue
        names = [os.path.basename(a) for a in args[:3]]
        found = [want[r] for r in want.keys() & set(args)]
        if "aider" in names and "--restore-chat-history" in args:
            try:                                      # Aider is opened by folder: its newest chat
                here = os.readlink(p[:-len("cmdline")] + "cwd")
            except OSError:
                here = ""
            found += [v for r, v in want.items() if v[0] == "aider" and
                      os.path.dirname(r.rsplit("#", 2)[0]) == here and _aider_latest(r)]
        for a, sid in found:
            if a in names and sid not in out:
                out[sid] = {"pid": int(p.split("/")[2]), "cwd": "", "name": "", "status": "idle",
                            "remote": False, "waitingFor": "", "tmux": "", "kind": "agent"}
    return out
