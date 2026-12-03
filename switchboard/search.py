"""Search inside every conversation, and count tokens used — one pass over the files.

The index lives in ~/.local/state/switchboard/search.db (SQLite with its
built-in full-text search, FTS5). It holds what you typed, Claude's replies and
one line per tool step, plus token counts per session per day. It is updated
incrementally: only the new end of each conversation file is read. Sessions
that are binned drop out of it; Claude's own files are only read, never changed.
"""

import fcntl
import json
import os
import re
import sqlite3
import time

from .core import STATE, _prompt_text, _tool_line
from .redact import redact

DB = os.path.join(STATE, "search.db")
LOCK = os.path.join(STATE, "search.lock")


def connect():
    os.makedirs(STATE, exist_ok=True)
    db = sqlite3.connect(DB, timeout=30)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS files(sid TEXT PRIMARY KEY, path TEXT, offset INTEGER);
        CREATE VIRTUAL TABLE IF NOT EXISTS msgs USING fts5(
            sid UNINDEXED, role UNINDEXED, ts UNINDEXED, text, tokenize='porter unicode61');
        CREATE TABLE IF NOT EXISTS usage(sid TEXT, day TEXT, input INTEGER, output INTEGER,
            cache_read INTEGER, cache_write INTEGER, PRIMARY KEY(sid, day));
        CREATE TABLE IF NOT EXISTS msgids(id TEXT PRIMARY KEY, sid TEXT);
    """)
    cols = [r[1] for r in db.execute("PRAGMA table_info(msgids)")]
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if "sid" not in cols or version < 2:  # older index: rebuild from scratch once
        db.executescript("DROP TABLE msgids; DELETE FROM usage; DELETE FROM msgs; "
                         "DELETE FROM files; "
                         "CREATE TABLE IF NOT EXISTS msgids(id TEXT PRIMARY KEY, sid TEXT);")
        db.execute("PRAGMA user_version = 4")
        db.commit()
    elif version == 3:           # messages that begin with "<" were left out: read the text
        db.executescript("DELETE FROM msgs; DELETE FROM files;")      # again (counts stay)
        db.execute("PRAGMA user_version = 4")
        db.commit()
    return db


def _clean_old(db, force=False):
    """Once, under the index lock: hide secrets already stored, then really erase them."""
    was = db.execute("PRAGMA user_version").fetchone()[0]
    if force or was == 2:
        hits = [(r, i) for i, t in db.execute("SELECT rowid, text FROM msgs")
                for r in [redact(t)] if r != t]
        db.executemany("UPDATE msgs SET text=? WHERE rowid=?", hits)
        db.execute("INSERT INTO msgs(msgs) VALUES('optimize')")
        if was == 2:
            db.execute("PRAGMA user_version = 3")
        db.commit()
        db.execute("VACUUM")
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def _local_day(ts):
    """Claude's timestamps are UTC ("...Z"): count usage on the local calendar day,
    the same days the Usage page shows."""
    import calendar
    try:
        t = calendar.timegm(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S"))
        return time.strftime("%Y-%m-%d", time.localtime(t))
    except ValueError:
        return ts[:10]


def _forget(db, sid):
    """Remove one session's text from the index. Its token counts stay: they were used, a
    fork may share them, and the reply ids stop them being counted twice on a restore."""
    for table in ("msgs", "files"):
        db.execute(f"DELETE FROM {table} WHERE sid=?", (sid,))


def _index_file(db, sid, path, start):
    """Read path from byte `start` to its last complete line. Returns new offset."""
    rows, use = [], {}
    with open(path, "rb") as fh:
        fh.seek(start)
        data = fh.read()
    end = data.rfind(b"\n")
    if end < 0:
        return start
    for raw in data[:end].split(b"\n"):
        if b'"user"' not in raw and b'"assistant"' not in raw:
            continue
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(e, dict) or not isinstance(e.get("message"), dict):
            continue
        ts = e.get("timestamp", "")
        msg = e["message"]
        if e.get("type") == "user":
            t = _prompt_text(e)
            if t:
                rows.append((sid, "user", ts, redact(t)))
            continue
        for x in msg.get("content") or []:
            if not isinstance(x, dict):
                continue
            if x.get("type") == "text" and str(x.get("text") or "").strip():
                rows.append((sid, "claude", ts, redact(x["text"])))
            elif x.get("type") == "tool_use":
                rows.append((sid, "tool", ts,
                             redact(_tool_line(x.get("name", "tool"), x.get("input")))))
        u, mid = msg.get("usage"), msg.get("id")
        # Claude writes one line per part of a reply, each repeating the same
        # usage: count each reply (message id) once.
        if u and mid and ts:
            cur = db.execute("INSERT OR IGNORE INTO msgids VALUES(?, ?)", (mid, sid))
            if cur.rowcount:
                d = use.setdefault(_local_day(ts), [0, 0, 0, 0])
                d[0] += u.get("input_tokens", 0) or 0
                d[1] += u.get("output_tokens", 0) or 0
                d[2] += u.get("cache_read_input_tokens", 0) or 0
                d[3] += u.get("cache_creation_input_tokens", 0) or 0
    db.executemany("INSERT INTO msgs(sid, role, ts, text) VALUES(?,?,?,?)", rows)
    for day, (a, b, c, d) in use.items():
        db.execute("""INSERT INTO usage VALUES(?,?,?,?,?,?) ON CONFLICT(sid, day) DO UPDATE SET
                      input=input+excluded.input, output=output+excluded.output,
                      cache_read=cache_read+excluded.cache_read,
                      cache_write=cache_write+excluded.cache_write""", (sid, day, a, b, c, d))
    return start + end + 1


def update(sessions, progress=None, block=False, clean=False):
    """Bring the index up to date. Returns (sessions read, seconds) or None if
    another process is already indexing (unless block=True)."""
    os.makedirs(STATE, exist_ok=True)
    lockfh = open(LOCK, "w")
    try:
        fcntl.flock(lockfh, fcntl.LOCK_EX | (0 if block else fcntl.LOCK_NB))
    except OSError:
        return None
    t0 = time.time()
    db = connect()
    _clean_old(db, clean)
    known = {sid: (p, off) for sid, p, off in db.execute("SELECT sid, path, offset FROM files")}
    live_ids = {s["id"] for s in sessions}
    for sid in set(known) - live_ids:                        # binned / gone
        _forget(db, sid)
    db.commit()
    # copies of other tools' chats are rewritten whole: a new time means read them afresh
    mark = lambda s: s["path"] + (f"#{s['mtime']}#{s['size']}" if s.get("agent") else "")
    todo = [s for s in sessions if s["size"] != known.get(s["id"], ("", 0))[1]
            or known.get(s["id"], (mark(s), 0))[0] != mark(s)]
    n = 0
    for i, s in enumerate(todo):
        was, off = known.get(s["id"], (mark(s), 0))
        path = s["path"]
        if s.get("agent") and was != mark(s):
            _forget(db, s["id"])
            off = 0
        if off > s["size"]:                                 # rewritten shorter (or moved)
            _forget(db, s["id"])
            off = 0
        try:
            new = _index_file(db, s["id"], s["path"], off)
        except OSError:
            continue
        db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?)", (s["id"], mark(s), new))
        db.commit()
        n += 1
        if progress:
            progress(i + 1, len(todo))
    db.close()
    lockfh.close()
    return n, round(time.time() - t0, 1)


def _fts_query(q):
    words = re.findall(r"[\w'’-]+", q)
    if not words:
        return None
    parts = [f'"{w}"' for w in words[:-1]] + [f'"{words[-1]}"*']    # last word: prefix
    return " ".join(parts)


def search(q, limit=3000):
    """{session id: (number of matches, best snippet)} for a query, best first."""
    fq = _fts_query(q)
    if not fq or not os.path.exists(DB):
        return {}
    db = connect()
    try:
        rows = db.execute("SELECT sid, rank, snippet(msgs, 3, '«', '»', '…', 14) FROM msgs "
                          "WHERE msgs MATCH ? ORDER BY rank LIMIT ?", (fq, limit)).fetchall()
    except sqlite3.OperationalError:
        return {}
    finally:
        db.close()
    out = {}
    for sid, rank, snip in rows:
        if sid in out:
            out[sid] = (out[sid][0] + 1, out[sid][1])
        else:
            out[sid] = (1, " ".join(snip.split()))
    return out


def usage_by_day(days=30):
    if not os.path.exists(DB):
        return []
    db = connect()
    since = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    rows = db.execute("SELECT day, sum(input), sum(output), sum(cache_read), sum(cache_write) "
                      "FROM usage WHERE day >= ? GROUP BY day ORDER BY day", (since,)).fetchall()
    db.close()
    return rows


def usage_by_session(days=None):
    if not os.path.exists(DB):
        return {}
    db = connect()
    q = ("SELECT sid, sum(input), sum(output), sum(cache_read), sum(cache_write) FROM usage "
         + ("WHERE day >= ? " if days else "") + "GROUP BY sid")
    args = (time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400)),) if days else ()
    rows = {r[0]: r[1:] for r in db.execute(q, args)}
    db.close()
    return rows


def status():
    if not os.path.exists(DB):
        return "not built yet"
    db = connect()
    n = db.execute("SELECT count(*) FROM files").fetchone()[0]
    m = db.execute("SELECT count(*) FROM msgs").fetchone()[0]
    db.close()
    return f"{n} sessions, {m:,} messages indexed"
