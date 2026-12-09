"""Search inside every conversation, and count tokens used — one pass over the files.

The index lives in ~/.local/state/musterpoint/search.db (SQLite with its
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
import urllib.parse
import time

from .core import STATE, _prompt_text, _tool_line, record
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
        db.execute("PRAGMA user_version = 5")
        db.commit()
    elif version in (3, 4):      # read the text again (counts stay): 3 left out messages that
        db.executescript("DELETE FROM msgs; DELETE FROM files;")      # begin with "<", 4 took in
        db.execute("PRAGMA user_version = 5")                         # copies of requests
        db.commit()
    return db


def reader():
    """Only to read: never changes the index, and never waits long for it."""
    return sqlite3.connect(f"file:{urllib.parse.quote(DB)}?mode=ro", uri=True, timeout=2)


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
    """Read path from byte `start` to its last complete line, a line at a time (some are
    gigabytes). Returns new offset. Nothing is committed here: all of it counts, or none."""
    rows, use = [], {}
    pos = start

    def flush():
        db.executemany("INSERT INTO msgs(sid, role, ts, text) VALUES(?,?,?,?)", rows)
        rows.clear()
    with open(path, "rb") as fh:
        fh.seek(start)
        for raw in fh:
            if not raw.endswith(b"\n"):
                break                                 # still being written
            pos += len(raw)
            if b'"user"' not in raw and b'"assistant"' not in raw:
                continue
            e = record(raw)
            if e is None or not isinstance(e.get("message"), dict):
                continue
            if e.get("type") not in ("user", "assistant"):
                continue                              # copies of requests, not messages
            ts = e.get("timestamp") if isinstance(e.get("timestamp"), str) else ""
            msg = e["message"]
            if e.get("type") == "user":
                t = _prompt_text(e)
                if t:
                    rows.append((sid, "user", ts, redact(t)))
                continue
            c = msg.get("content")
            for x in c if isinstance(c, list) else []:
                if not isinstance(x, dict):
                    continue
                if x.get("type") == "text" and isinstance(x.get("text"), str) and x["text"].strip():
                    rows.append((sid, "claude", ts, redact(x["text"])))
                elif x.get("type") == "tool_use":
                    rows.append((sid, "tool", ts,
                                 redact(_tool_line(str(x.get("name") or "tool"), x.get("input")))))
            if len(rows) > 2000:
                flush()
            u, mid = msg.get("usage"), msg.get("id")
            # Claude writes one line per part of a reply, each repeating the same
            # usage: count each reply (message id) once.
            if isinstance(u, dict) and isinstance(mid, str) and mid and ts:
                cur = db.execute("INSERT OR IGNORE INTO msgids VALUES(?, ?)", (mid, sid))
                if cur.rowcount:
                    d = use.setdefault(_local_day(ts), [0, 0, 0, 0])
                    for n, k in enumerate(("input_tokens", "output_tokens", "cache_read_input_tokens",
                                           "cache_creation_input_tokens")):
                        d[n] += u[k] if isinstance(u.get(k), int) else 0
    flush()
    for day, (a, b, c, d) in use.items():
        db.execute("""INSERT INTO usage VALUES(?,?,?,?,?,?) ON CONFLICT(sid, day) DO UPDATE SET
                      input=input+excluded.input, output=output+excluded.output,
                      cache_read=cache_read+excluded.cache_read,
                      cache_write=cache_write+excluded.cache_write""", (sid, day, a, b, c, d))
    return pos


def update(sessions, progress=None, block=False, clean=False):
    """Bring the index up to date. Returns (sessions read, seconds) or None if
    another process is already indexing (unless block=True)."""
    os.makedirs(STATE, exist_ok=True)
    lockfh = open(LOCK, "w")
    try:
        fcntl.flock(lockfh, fcntl.LOCK_EX | (0 if block else fcntl.LOCK_NB))
    except OSError:
        return None
    try:
        return _update(sessions, progress, clean)
    finally:
        lockfh.close()


def _damaged(e):
    return isinstance(e, sqlite3.DatabaseError) and any(
        w in str(e) for w in ("malformed", "not a database", "disk image"))


def _update(sessions, progress, clean):
    t0 = time.time()
    try:
        db = connect()
        _clean_old(db, clean)
        db.execute("SELECT count(*) FROM files").fetchone()
    except sqlite3.DatabaseError as e:
        if not _damaged(e):
            raise
        for end in ("", "-wal", "-shm"):             # put it aside and read everything again
            if os.path.exists(DB + end):
                os.replace(DB + end, DB + ".bad" + end)
        db = connect()
    known = {sid: (p, off) for sid, p, off in db.execute("SELECT sid, path, offset FROM files")}
    live_ids = {s["id"] for s in sessions}
    from . import core
    for sid in set(known) - live_ids if not core.partial[0] else ():     # binned / gone (not when a
        _forget(db, sid)                                                  # folder couldn't be read)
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
        except sqlite3.DatabaseError as e:
            if _damaged(e):
                raise
            db.rollback()
            continue
        except Exception:                            # one odd file must not stop the others
            db.rollback()
            continue
        db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?)", (s["id"], mark(s), new))
        db.commit()
        n += 1
        if progress:
            progress(i + 1, len(todo))
    db.close()
    return n, round(time.time() - t0, 1)


def _fts_query(q):
    words = re.findall(r"[\w'’-]+", q)
    if not words:
        return None
    parts = [f'"{w}"' for w in words[:-1]] + [f'"{words[-1]}"*']    # last word: prefix
    return " ".join(parts)


def search(q, limit=600):
    """{session id: (number of matches, best snippet)} for a query, best first."""
    fq = _fts_query(q)
    if not fq or not os.path.exists(DB):
        return {}
    try:
        db = reader()
    except sqlite3.Error:
        return {}
    try:
        # best first, with a piece of the text; then every other session that matches
        rows = db.execute("SELECT sid, rank, snippet(msgs, 3, '«', '»', '…', 14) FROM msgs "
                          "WHERE msgs MATCH ? ORDER BY rank LIMIT ?", (fq, limit)).fetchall()
        counts = dict(db.execute("SELECT sid, count(*) FROM msgs WHERE msgs MATCH ? GROUP BY sid", (fq,)))
    except sqlite3.Error:
        return {}
    finally:
        db.close()
    out = {}
    for sid, _rank, snip in rows:
        if sid not in out:
            out[sid] = (counts.get(sid, 1), " ".join(snip.split()))
    for sid, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        out.setdefault(sid, (n, ""))
    return out


def search_any(terms, extra=None, limit=60):
    """Sessions that mention MANY of these terms (any of them may be missing), best first.
    extra: {session id: more text to look in, e.g. its summary}. Returns
    [(session id, terms found, snippet)]."""
    found, snips = {}, {}
    try:
        db = reader()
    except sqlite3.Error:
        db = None
    def phrase(t):                                    # the words together, in this order
        words = re.findall(r"[\w'’-]+", t)
        return '"' + " ".join(w.replace('"', "") for w in words) + '"' if words else ""
    for t in terms:
        words = re.findall(r"[\w'’]+", t)
        # "graphene os" may be written "grapheneos" or "graphene-os": try each way
        ways = [phrase(t)] + (['"' + "".join(words) + '"'] if 1 < len(words) <= 3 else [])
        if db is None or not ways[0]:
            continue
        for q in ways:
            try:
                rows = db.execute("SELECT sid, count(*) FROM msgs WHERE msgs MATCH ? GROUP BY sid", (q,)).fetchall()
            except sqlite3.Error:
                continue
            for sid, n in rows:
                found.setdefault(sid, {})[t] = found.get(sid, {}).get(t, 0) + n
    for sid, text in (extra or {}).items():
        low = text.lower()
        for t in terms:
            if re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", low):     # whole words: "api" is not in "rapid"
                found.setdefault(sid, {})[t] = found.get(sid, {}).get(t, 0) + 3   # a summary counts more
    import math
    # A word found in few sessions says much more than one found in most of them
    n_all = max(1, len(set(extra or {}) | set(found)))
    if db is not None:
        try:
            n_all = max(n_all, db.execute("SELECT count(*) FROM files").fetchone()[0])
        except sqlite3.Error:
            pass
    df = {}
    for hits in found.values():
        for t in hits:
            df[t] = df.get(t, 0) + 1
    weight = {t: math.log(1 + n_all / d) for t, d in df.items()}
    # A huge conversation contains nearly every word somewhere: count a word found a few times
    # in a short one for more than the same in a very long one (as search engines do, "BM25")
    size = {}
    if db is not None:
        try:
            size = dict(db.execute("SELECT sid, count(*) FROM msgs GROUP BY sid"))
        except sqlite3.Error:
            pass
    avg = (sum(size.values()) / len(size)) if size else 1

    def part(sid, n):
        norm = 1.2 * (0.25 + 0.75 * size.get(sid, avg) / avg)
        return n * 2.2 / (n + norm)
    score = {sid: sum(weight[t] * part(sid, n) for t, n in hits.items()) for sid, hits in found.items()}
    best = sorted(score, key=lambda k: -score[k])[:limit]
    for sid in best:                                  # a piece of text with the commonest term found
        if db is None:
            break
        t = max(found[sid], key=lambda k: found[sid][k])
        try:
            best_t = max(found[sid], key=lambda k: weight.get(k, 0))     # the most telling word
            r = None
            joined = '"' + "".join(re.findall(r"[\w'’]+", best_t)) + '"'
            for q in dict.fromkeys([phrase(best_t), joined]):    # the way it was written, either way
                r = db.execute("SELECT snippet(msgs, 3, '«', '»', '…', 14) FROM msgs WHERE msgs MATCH ? AND sid=? "
                               "ORDER BY rank LIMIT 1", (q, sid)).fetchone()
                if r:
                    break
            snips[sid] = " ".join(r[0].split()) if r else ""
        except sqlite3.Error:
            snips[sid] = ""
    if db is not None:
        db.close()
    return [(sid, sorted(found[sid], key=lambda k: -weight.get(k, 0)), snips.get(sid, "")) for sid in best]


def _usage_by_day(days=30):
    if not os.path.exists(DB):
        return []
    db = reader()
    since = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    rows = db.execute("SELECT day, sum(input), sum(output), sum(cache_read), sum(cache_write) "
                      "FROM usage WHERE day >= ? GROUP BY day ORDER BY day", (since,)).fetchall()
    db.close()
    return rows


def usage_by_day(*a, **k):
    try:
        return _usage_by_day(*a, **k)
    except sqlite3.Error:                         # a damaged index: an empty page, not an error
        return {} if "usage_by_day" == "usage_by_session" else []


def _usage_by_session(days=None):
    if not os.path.exists(DB):
        return {}
    db = reader()
    q = ("SELECT sid, sum(input), sum(output), sum(cache_read), sum(cache_write) FROM usage "
         + ("WHERE day >= ? " if days else "") + "GROUP BY sid")
    args = (time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400)),) if days else ()
    rows = {r[0]: r[1:] for r in db.execute(q, args)}
    db.close()
    return rows


def usage_by_session(*a, **k):
    try:
        return _usage_by_session(*a, **k)
    except sqlite3.Error:                         # a damaged index: an empty page, not an error
        return {} if "usage_by_session" == "usage_by_session" else []


def status():
    if not os.path.exists(DB):
        return "not built yet"
    db = reader()
    n = db.execute("SELECT count(*) FROM files").fetchone()[0]
    m = db.execute("SELECT count(*) FROM msgs").fetchone()[0]
    db.close()
    return f"{n} sessions, {m:,} messages indexed"
