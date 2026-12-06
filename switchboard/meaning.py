"""Search by meaning: a small model turns every piece of every conversation into a list of numbers
(an "embedding") so that pieces about the same thing get similar numbers, whatever words they use.
Your description is turned into numbers the same way, and the closest pieces win.

The model (nomic-embed-text, 146 MB) runs with llama.cpp's llama-server on the processor only, so the
graphics card stays free. It starts when you search (about a second) and closes as soon as the search
is done; the background helper does the same when it reads new sessions. What it reads comes
from Switchboard's own search index, where secrets are already hidden.
"""

import hashlib
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import threading
import time
import urllib.request

from .core import CFG, HOME, STATE, _private_dir, atomic_write, cached_summary

MODEL_URL = ("https://huggingface.co/nomic-ai/nomic-embed-text-v1.5-GGUF/resolve/main/"
             "nomic-embed-text-v1.5.Q8_0.gguf")
MODEL_SHA = "3e24342164b3d94991ba9692fdc0dd08e3fd7362e0aacc396a9a5c54a544c3b7"
MODEL = os.path.expanduser(CFG.get("meaning_model") or os.path.join(
    HOME, ".local", "share", "switchboard", "models", "nomic-embed-text-v1.5.Q8_0.gguf"))
PORT = int(CFG.get("meaning_port") or 8094)
URL = f"http://127.0.0.1:{PORT}"
DB = os.path.join(STATE, "meaning.db")
PIDFILE = os.path.join(STATE, "meaning.pid")
USED = os.path.join(STATE, "meaning.last-used")
IDLE = 10 * 60
PIECE = 900                                          # letters per piece of conversation
MOST = 400                                           # pieces per session, about at most
_lock = threading.Lock()


def program():
    p = os.path.expanduser(CFG.get("own_server_bin") or "") or shutil.which("llama-server") or ""
    return p if p and os.access(p, os.X_OK) else ""


def missing():
    """Why search by meaning can't run here, or ""."""
    try:
        import numpy  # noqa: F401
    except ImportError:
        return "it needs Python's numpy (on Debian, Ubuntu or Mint: sudo apt install python3-numpy)"
    if not program():
        return "it needs llama.cpp's llama-server (set \"own_server_bin\" in the settings)"
    if not os.path.isfile(MODEL):
        return "the search model isn't downloaded yet (146 MB)"
    return ""


def download(progress=None):
    """Fetch the model and check its fingerprint. Returns a problem or ""."""
    os.makedirs(os.path.dirname(MODEL), exist_ok=True)
    part = MODEL + ".part"
    h = hashlib.sha256()
    try:
        with urllib.request.urlopen(MODEL_URL, timeout=60) as r, open(part, "wb") as fh:
            total, got = int(r.headers.get("Content-Length") or 0), 0
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                fh.write(b)
                h.update(b)
                got += len(b)
                if progress and total:
                    progress(got / total)
    except OSError as e:
        return f"the download stopped: {e}"
    if h.hexdigest() != MODEL_SHA:
        os.unlink(part)
        return "the download didn't match the expected file, so it was not kept"
    os.replace(part, MODEL)
    return ""


def _up():
    try:
        with urllib.request.urlopen(URL + "/health", timeout=2) as r:
            return b"ok" in r.read()
    except OSError:
        return False


def ensure(wait=60):
    """The model, running (started now if need be). Returns a problem or ""."""
    import fcntl
    _private_dir(STATE)
    with _lock, open(os.path.join(STATE, "meaning.lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)               # the window and the helper: one starts it
        if _up():
            open(USED, "w").close()
            return ""
        bad = missing()
        if bad:
            return bad
        env = dict(os.environ, CUDA_VISIBLE_DEVICES="")          # the processor only
        nice = ["nice", "-n", "15"] if shutil.which("nice") else []     # gives way to everything else
        p = subprocess.Popen(nice + [program(), "-m", MODEL, "--embeddings", "-ngl", "0", "--host", "127.0.0.1",
                              "--port", str(PORT), "-c", "2048", "-b", "2048", "-ub", "2048",
                              "-t", str(max(2, (os.cpu_count() or 4) // 2))],
                             env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        end = time.time() + wait
        while time.time() < end:
            if p.poll() is not None:
                return "the search model wouldn't start"
            if _up():
                atomic_write(PIDFILE, str(p.pid))    # only once it answers
                open(USED, "w").close()
                return ""
            time.sleep(0.3)
        p.terminate()                                # never left running in the background
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
        return "the search model took too long to start"


def stop(only_if_idle=False):
    """Stop the model (when it has been idle for 10 minutes, if asked). Returns True if stopped."""
    try:
        pid = int(open(PIDFILE).read())
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            cmd = fh.read()
        ours = b"--embeddings" in cmd and str(PORT).encode() in cmd
    except (OSError, ValueError):
        return False
    if not ours:
        return False
    if only_if_idle:
        try:
            if time.time() - os.path.getmtime(USED) < IDLE:
                return False
        except OSError:
            pass
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return False
    return True


def embed(texts, query=False):
    """Numbers for each text (the model wants to know which side of the search each is on)."""
    import numpy as np
    pre = "search_query: " if query else "search_document: "
    out = []
    for n in range(0, len(texts), 64):
        body = json.dumps({"input": [pre + t[:1800] for t in texts[n:n + 64]]}).encode()
        req = urllib.request.Request(URL + "/v1/embeddings", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            out += [d["embedding"] for d in json.load(r)["data"]]
    _private_dir(STATE)
    open(USED, "w").close()
    v = np.array(out, dtype="float32")
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def _db():
    _private_dir(STATE)
    for attempt in (1, 2):
        try:
            db = sqlite3.connect(DB, timeout=30)
            db.executescript("""CREATE TABLE IF NOT EXISTS pieces(sid TEXT, n INTEGER, h TEXT, text TEXT, vec BLOB,
                                                                 PRIMARY KEY(sid, n));
                                CREATE TABLE IF NOT EXISTS done(sid TEXT PRIMARY KEY, sig TEXT);
                                CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);""")
            made = dict(db.execute("SELECT k, v FROM meta")).get("model")
            if made != os.path.basename(MODEL):      # numbers from another model don't compare
                db.executescript("DELETE FROM pieces; DELETE FROM done;")
                db.execute("INSERT OR REPLACE INTO meta VALUES('model', ?)", (os.path.basename(MODEL),))
                db.commit()
            return db
        except sqlite3.DatabaseError:
            if attempt == 2:
                raise
            for end in ("", "-wal", "-shm"):         # damaged: put it aside and read everything again
                if os.path.exists(DB + end):
                    os.replace(DB + end, DB + ".bad" + end)


def pieces(s):
    """The pieces of one session to look in: its title and summary, then its conversation."""
    from . import search
    rec = cached_summary(s)[0]
    sm = rec["summary"] if rec else {}
    head = " · ".join(x for x in [s["title"], sm.get("about", "")] + list(sm.get("done") or [])
                      + list(sm.get("outstanding") or []) if x)
    out = [head] if head else []
    db = None
    try:
        db = search.reader()
        rows = db.execute("SELECT role, text FROM msgs WHERE sid=? AND role != 'tool' ORDER BY rowid",
                          (s["id"],)).fetchall()
    except sqlite3.Error:
        rows = []
    finally:
        if db is not None:
            db.close()
    buf = ""
    for role, text in rows:
        line = ("You: " if role == "user" else "AI: ") + " ".join(text.split())
        if buf and len(buf) + len(line) > PIECE:
            out.append(buf)
            buf = ""
        buf = (buf + "\n" + line)[:PIECE * 2] if buf else line[:PIECE * 2]
    if buf:
        out.append(buf)
    if len(out) > MOST:
        # A huge session: every 2nd (or 3rd...) piece. The pieces are always cut from the start in the
        # same way, so as the session grows, the ones already read stay the same and aren't sent again
        step = -(-len(out) // MOST)
        out = out[:1] + out[1::step]
    return out


def _sig(s, rec):
    """What, if it changes, means a session must be read again. Other tools' chats are rewritten whole,
    so their time counts too."""
    return f"{s['size']}:{rec.get('made_at') if rec else ''}" + (f":{s['mtime']}" if s.get("agent") else "")


def refresh(sessions, progress=None, most=None):
    """Bring the numbers up to date: only new or changed pieces are sent to the model. most: read at
    most this many sessions now, newest first (the background helper reads the rest)."""
    import numpy as np
    db = _db()
    done = dict(db.execute("SELECT sid, sig FROM done"))
    want = {s["id"]: s for s in sessions}
    from . import core
    for sid in set(done) - set(want) if not core.partial[0] else ():    # binned or gone
        db.execute("DELETE FROM pieces WHERE sid=?", (sid,))
        db.execute("DELETE FROM done WHERE sid=?", (sid,))
    db.commit()                                      # kept even when nothing else changes
    todo = []
    for s in sessions:
        rec = cached_summary(s)[0]
        sig = _sig(s, rec)
        if done.get(s["id"]) != sig:
            todo.append((s, sig))
    todo.sort(key=lambda x: -x[0]["mtime"])
    if most is not None:
        todo = todo[:most]
    for k, (s, sig) in enumerate(todo):
        ps = pieces(s)
        old = {h: v for h, v in db.execute("SELECT h, vec FROM pieces WHERE sid=?", (s["id"],))}
        hs = [hashlib.sha1(p.encode()).hexdigest() for p in ps]
        need = [i for i, h in enumerate(hs) if h not in old]
        vecs = embed([ps[i] for i in need]) if need else []
        new = dict(zip(need, vecs))
        db.execute("DELETE FROM pieces WHERE sid=?", (s["id"],))
        db.executemany("INSERT INTO pieces VALUES(?,?,?,?,?)", [
            (s["id"], i, hs[i], ps[i], new[i].tobytes() if i in new else old[hs[i]]) for i in range(len(ps))])
        db.execute("INSERT OR REPLACE INTO done VALUES(?, ?)", (s["id"], sig))
        db.commit()
        if progress:
            progress(k + 1, len(todo))
    db.close()
    return len(todo)


def waiting(sessions):
    """How many sessions haven't been read by the search model yet (or have changed since)."""
    try:
        db = _db()
        done = dict(db.execute("SELECT sid, sig FROM done"))
        db.close()
    except sqlite3.Error:
        return len(sessions)
    n = 0
    for s in sessions:
        rec = cached_summary(s)[0]
        n += done.get(s["id"]) != _sig(s, rec)
    return n


def find_both(text, extra=None, limit=30):
    """By meaning AND by your own words, blended: a conversation that says the same thing in other
    words is found, and so is one where a telling word of yours appears in a small part of a long
    session. Returns [(session id, closeness 0-100, the best piece)]."""
    import re
    from . import core, search
    by_meaning = find(text, limit=200)
    words = [w for w in re.findall(r"[\w'’-]+", text.lower()) if len(w) > 2 and w not in core.STOP]
    by_words = search.search_any(words, extra, limit=200) if words else []
    score, piece = {}, {}
    for r, (sid, _c, p) in enumerate(by_meaning):    # "reciprocal rank fusion": a good place in
        score[sid] = score.get(sid, 0) + 1 / (30 + r)        # either list counts
        piece[sid] = p
    for r, (sid, _found, snip) in enumerate(by_words):
        score[sid] = score.get(sid, 0) + 1.2 / (30 + r)      # your own words count a little more
        if snip:
            piece[sid] = snip
    best = sorted(score, key=lambda k: -score[k])[:limit]
    top = score[best[0]] if best else 1
    return [(sid, round(100 * score[sid] / top), piece.get(sid, "")) for sid in best]


def find(text, limit=30):
    """[(session id, closeness 0-1, the closest piece)] for a description, closest first."""
    import numpy as np
    q = embed([text], query=True)[0]
    db = _db()
    rows = db.execute("SELECT sid, text, vec FROM pieces").fetchall()
    db.close()
    if not rows:
        return []
    m = np.frombuffer(b"".join(r[2] for r in rows), dtype="float32").reshape(len(rows), -1)
    sims = m @ q
    best = {}
    for (sid, piece, _v), sim in zip(rows, sims):
        best.setdefault(sid, []).append((float(sim), piece))
    scored = []
    for sid, xs in best.items():
        xs.sort(reverse=True)
        top = xs[:3]
        score = top[0][0] + 0.15 * sum(x for x, _p in top[1:])      # its closest piece counts most
        scored.append((score, sid, top[0][0], top[0][1]))
    scored.sort(reverse=True)
    return [(sid, close, piece) for _s, sid, close, piece in scored[:limit]]
