"""Other coding agents beside Claude Code: Codex and OpenCode.

Their chats are read (never changed) and kept as small private copies in Claude's own
layout, with secrets hidden, so the list, search, reader and summaries work on them.
Each gets its own made-up id, so it can never be mistaken for a Claude session.
"""

import fcntl
import glob
import json
import os
import shutil
import sqlite3
import time
import uuid

from . import core
from .redact import redact

NAMES = {"claude": "Claude", "codex": "Codex", "opencode": "OpenCode"}
DIR = os.path.join(core.STATE, "agents")
CODEX = os.environ.get("CODEX_HOME") or os.path.join(core.HOME, ".codex")
OPENCODE_DB = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(
    core.HOME, ".local", "share"), "opencode", "opencode.db")
SPACE = uuid.UUID("5f0c2f6e-6a52-4c0e-9d0b-7c1f5a3d2e10")
EVERY = 20                        # seconds between looks for changes
MAX_TEXT = 60_000
SHAPE = 2                         # raise when what is copied changes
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
    return ["claude"] + [a for a in ("codex", "opencode") if program(a)]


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
                    if not text.startswith(("<", "# AGENTS.md")):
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
    db = sqlite3.connect(f"file:{OPENCODE_DB}?mode=ro", uri=True, timeout=3)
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
        ts = _iso((d.get("time") or {}).get("created") or when)
        if kind == "user" and d.get("text"):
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
    db = sqlite3.connect(f"file:{OPENCODE_DB}?mode=ro", uri=True, timeout=3)
    try:
        rows = db.execute("SELECT id, title, directory, time_updated, time_created FROM session_v2 "
                          "WHERE parent_id IS NULL").fetchall()
        count = dict(db.execute("SELECT session_id, count(*) FROM session_message GROUP BY 1"))
    finally:
        db.close()
    for real, title, cwd, upd, made in rows:
        if not isinstance(real, str) or not real.replace("_", "").isalnum():
            continue
        yield real, [upd, count.get(real, 0), title], (upd or made or 0) / 1000, \
            (lambda real=real, t=title, c=cwd: _opencode_lines(real, t or "", c or ""))


SOURCES = {"codex": _codex, "opencode": _opencode}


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
            except (OSError, sqlite3.Error):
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
                except (OSError, sqlite3.Error):
                    continue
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
        if core.SESSION_ID.match(sid) and v.get("agent") in SOURCES:
            yield v["agent"], sid, v["real"], _copy(v["agent"], sid)


def command(agent, real="", message="", model=""):
    """The command (a list) that resumes a chat, or starts one when real is empty."""
    p = program(agent)
    if not p:
        return None, f"{NAMES[agent]} isn't installed here"
    if agent == "codex":
        argv = [p] + (["resume", real] if real else []) + (["-m", model] if model else [])
        return argv + (["--", message] if message else []), ""
    if message:
        return None, "OpenCode can't be given a first message from here: type it when it opens"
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
        names = [os.path.basename(a) for a in args[:2]]
        for real in want.keys() & set(args):
            a, sid = want[real]
            if a in names and sid not in out:
                out[sid] = {"pid": int(p.split("/")[2]), "cwd": "", "name": "", "status": "idle",
                            "remote": False, "waitingFor": "", "tmux": "", "kind": "agent"}
    return out
