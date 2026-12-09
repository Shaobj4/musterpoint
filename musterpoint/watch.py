"""The background helper (musterpoint --watch), started at login.

Every 2 seconds it looks at which Claude sessions are running and what they are
doing (Claude writes that to ~/.claude/sessions/<pid>.json), and:

  * alerts you when a session stops to ask you something ("needs you"), or
    finishes a piece of work while you're looking at another window;
  * keeps summaries fresh: once a session has been quiet for 90 seconds and has
    grown since its last summary, the local model summarises it again (at most
    every 15 minutes per session); and slowly fills in summaries for anything
    active in the last 7 days;
  * stops our own copy of the local model once it has sat unused for 10 minutes.

Only one helper runs at a time (a lock file). Alerts can be switched off in the
window's menu; the choice lives in state.json.
"""

import fcntl
import html
import threading
import queue

from .core import *          # noqa: F401,F403
from .core import _windows, _alive  # noqa: F401

LOCK = os.path.join(STATE, "watch.lock")
PIDFILE = os.path.join(STATE, "watch.pid")


def stop():
    """Stop the running helper (by its recorded process number). Returns a message."""
    try:
        pid = int(open(PIDFILE).read())
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            cmd = fh.read()
        if b"--watch" not in cmd or (b"musterpoint" not in cmd and b"switchboard" not in cmd):
            return "no helper running"
        os.kill(pid, signal.SIGTERM)
        return f"stopped the helper (process {pid})"
    except (OSError, ValueError):
        return "no helper running"
QUIET_BEFORE_SUMMARY = 90
MIN_GAP_PER_SESSION = 15 * 60
BACKFILL_DAYS = 7
MIN_BUSY_FOR_ALERT = 30


def active_window_title():
    try:
        r = subprocess.run(["xprop", "-root", "_NET_ACTIVE_WINDOW"], capture_output=True,
                           text=True).stdout.split()
    except OSError:
        return ""
    if not r:
        return ""
    try:
        wid = int(r[-1], 16)
    except ValueError:
        return ""
    for w, t in _windows():
        if int(w, 16) == wid:
            return t
    return ""


def _looking_at(s, lv):
    t = active_window_title()
    names = {n for n in (s.get("title", ""), s.get("title", "")[:40], lv.get("name", "")) if n}
    return bool(t) and any(t == n or (len(n) >= 12 and t.startswith(n)) for n in names)


def notify(title, body, s, lv, urgent=False):
    """Desktop alert with a Show button that brings the session's window forward."""
    print(time.strftime("%H:%M:%S"), "alert:", title, "|", body, flush=True)

    def run():
        cmd = ["notify-send", "-a", "Musterpoint", "-i", ICON,
               "-A", "show=Show"]
        if urgent:
            cmd += ["-u", "critical"]
        # Notification daemons may render markup, and conversation text ends up here.
        esc = lambda t: html.escape(str(t), quote=False)
        try:
            r = subprocess.run(cmd + ["--", esc(title), esc(body)], capture_output=True, text=True)
            if r.returncode:                          # older ones know no buttons: without one
                r = subprocess.run([x for x in cmd if x not in ("-A", "show=Show")]
                                   + ["--", esc(title), esc(body)], capture_output=True, text=True)
            if r.returncode:
                print(time.strftime("%H:%M:%S"), "alert not shown:", r.stderr.strip()[:200], flush=True)
        except OSError as e:
            print(time.strftime("%H:%M:%S"), "alert not shown:", e, flush=True)
            return
        if r.stdout.strip() == "show":
            live = live_sessions().get(s["id"]) if s.get("id") else None
            if live:
                focus_session(s, live)
            elif not s.get("id"):                # the digest: open the app on Today
                subprocess.Popen([SELF, "--today"],
                                 start_new_session=True)
    threading.Thread(target=run, daemon=True).start()


def gpu_busy(limit=40):
    """True while the graphics card is working hard (a game, say): automatic
    summaries wait, so they never cause stutter."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True,
                           timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return False                    # no NVIDIA card (or tool): never block summaries
    try:
        return int(r.strip().split()[0]) > limit
    except (ValueError, IndexError):
        return False


class Watcher:

    def __init__(self, interval=2):
        self.interval = interval
        self.prev, self.busy_since, self.quiet_since = {}, {}, {}
        self.last_summary_try = {}
        self.sessions, self.by_id, self.sessions_at = [], {}, 0
        self.jobs = queue.Queue()
        self.digesting = False
        self.queued = set()

    def refresh_sessions(self, force=False):
        if force or time.time() - self.sessions_at > 60:
            try:
                self.sessions = all_sessions()
                self.by_id = {s["id"]: s for s in self.sessions}
                self.read_ok = True                   # an empty list is real only if reading worked
            except Exception:
                self.read_ok = False
            self.sessions_at = time.time()

    def want_summary(self, sid):
        s = self.by_id.get(sid)
        if not s or sid in self.queued or is_small(s):
            return
        if time.time() - self.last_summary_try.get(sid, 0) < MIN_GAP_PER_SESSION:
            return
        if not (needs_summary(s) if update_by_itself() else missing_summary(s)):
            return                                   # an old summary is kept unless you ask
        self.queued.add(sid)
        self.jobs.put(sid)

    def summariser(self):
        while True:
            sid = self.jobs.get()
            while gpu_busy():
                time.sleep(60)
            try:
                self.refresh_sessions(force=True)
                s = self.by_id.get(sid)
                self.last_summary_try[sid] = time.time()
                if s and (needs_summary(s) if update_by_itself() else missing_summary(s)):
                    ok, rec = summarise(s)
                    print(time.strftime("%H:%M:%S"), "summary", s["title"][:50],
                          "ok" if ok else rec, flush=True)
            except Exception as e:                    # one bad job must not stop the worker
                print(time.strftime("%H:%M:%S"), "summary failed:", e, flush=True)
            finally:
                self.queued.discard(sid)
            time.sleep(5)

    def backfill(self):
        """Fill in summaries for recent sessions, one at a time, when idle."""
        cutoff = time.time() - BACKFILL_DAYS * 86400
        live = {k: v for k, v in live_sessions().items()}
        now = time.time()
        for s in self.sessions:
            lv = live.get(s["id"])
            if lv and (lv["status"] in ("busy", "shell") or
                       now - self.quiet_since.get(s["id"], now) < QUIET_BEFORE_SUMMARY):
                continue                      # still working: summarise once it's quiet
            if s["mtime"] >= cutoff and self.jobs.qsize() < 2:
                self.want_summary(s["id"])

    def read_for_search(self):
        from . import meaning
        try:
            if meaning.ensure():
                return
            n = meaning.refresh(self.sessions, most=40)       # a little at a time, at low priority
            print(time.strftime("%H:%M:%S"), "search model read", n, "sessions", flush=True)
            meaning.stop()                                    # and closes again straight away
        except Exception as e:
            print(time.strftime("%H:%M:%S"), "search model reading failed:", e, flush=True)
        finally:
            self.reading = False

    def look_family(self):
        from . import family
        try:
            found = family.look(self.sessions)
            print(time.strftime("%H:%M:%S"), "family scan:", len(found), "possible links", flush=True)
        except Exception as e:
            print(time.strftime("%H:%M:%S"), "family scan failed:", e, flush=True)
        finally:
            self.looking = False

    def write_digest(self):
        try:
            ok, rec = make_digest(self.sessions)
            if ok:
                print(time.strftime("%H:%M:%S"), "daily digest written", flush=True)
                if load_state()["alerts"].get("digest", True):
                    notify("☀ Your daily digest is ready",
                           rec["digest"].get("headline", "")[:200], {"id": "", "title": ""}, {})
        finally:
            self.digesting = False

    def step(self):
        live = {k: v for k, v in live_sessions().items() if k and v["kind"] == "interactive"}
        note_lost(getattr(self, "prev_live", {}), live)     # a crash, seen with no window open
        self.prev_live = live
        st = load_state()
        now = time.time()
        if set(live) - set(self.by_id) and now - self.sessions_at > 20:
            self.refresh_sessions(force=True)       # one with no messages yet isn't listed: don't
                                                    # read everything again every 2 seconds
        for sid, lv in live.items():
            new, old = lv["status"], self.prev.get(sid)
            s = self.by_id.get(sid, {"id": sid, "title": lv["name"]})
            if new in ("busy", "shell"):
                self.busy_since.setdefault(sid, now)
                self.quiet_since.pop(sid, None)
            else:
                self.quiet_since.setdefault(sid, now)
            if old is not None and new != old:
                if new == "waiting" and st["alerts"].get("needs", True):
                    notify(f"⏳ {s['title'][:60]} needs you",
                           {"input needed": "Claude is asking you a question."}.get(
                               lv.get("waitingFor") or "", lv.get("waitingFor")
                               or "Claude is asking you something."), s, lv, True)
                elif new == "idle" and old in ("busy", "shell") and st["alerts"].get("finished", True):
                    took = now - self.busy_since.get(sid, now)
                    if took >= MIN_BUSY_FOR_ALERT and not _looking_at(s, lv):
                        notify(f"✅ {s['title'][:60]} has finished",
                               f"Worked for {int(took // 60)} min {int(took % 60)} s.", s, lv)
            if new not in ("busy", "shell"):
                self.busy_since.pop(sid, None)
                if now - self.quiet_since.get(sid, now) >= QUIET_BEFORE_SUMMARY:
                    self.refresh_sessions()
                    self.want_summary(sid)
        if set(live) != set(self.prev):          # sessions opened or closed
            try:
                snapshot(live, self.sessions)    # so reopen-after-reboot is right
            except Exception as e:
                print(time.strftime("%H:%M:%S"), "snapshot failed:", e, flush=True)
        self.prev = {k: v["status"] for k, v in live.items()}

    def run(self):
        os.makedirs(STATE, exist_ok=True)
        self.lockfh = open(LOCK, "w")
        try:
            fcntl.flock(self.lockfh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            print("Another helper is already running; nothing to do.")
            return
        with open(PIDFILE, "w") as fh:
            fh.write(str(os.getpid()))
        print(time.strftime("%H:%M:%S"), "Musterpoint helper started", flush=True)
        self.refresh_sessions(force=True)
        threading.Thread(target=self.summariser, daemon=True).start()
        n = 0
        while True:
            try:
                self.step()
                if n % 30 == 0:                     # every 60 s: keep search fresh
                    try:
                        from . import search
                        if getattr(self, "read_ok", False):
                            search.update(self.sessions)
                    except Exception as e:           # alerts and the digest go on
                        print(time.strftime("%H:%M:%S"), "search index failed:", e, flush=True)
                if n % 150 == 0 and time.localtime().tm_hour >= 6 and \
                        not os.path.exists(digest_path()) and not self.digesting \
                        and not gpu_busy():
                    self.digesting = True            # once each morning, off the poll loop
                    threading.Thread(target=self.write_digest, daemon=True).start()
                if n % 150 == 75 and not getattr(self, "looking", False):
                    from . import family             # with the summaries: at most every 6 hours
                    if time.time() - family.looked() > 6 * 3600:
                        self.looking = True
                        threading.Thread(target=self.look_family, daemon=True).start()
                if n % 15 == 0:                     # every 30 s
                    from . import meaning
                    if n % 300 == 15 and not getattr(self, "reading", False) and not gpu_busy() \
                            and not meaning.missing() and meaning.waiting(self.sessions):
                        self.reading = True           # every 10 minutes: the search model reads what is new
                        threading.Thread(target=self.read_for_search, daemon=True).start()
                    meaning.stop(only_if_idle=True)
                    if stop_own_llm_if_idle():
                        print(time.strftime("%H:%M:%S"), "stopped the idle model copy", flush=True)
                    self.refresh_sessions()
                    self.backfill()
            except Exception as e:                  # keep running whatever happens
                print(time.strftime("%H:%M:%S"), "error:", e, flush=True)
            n += 1
            time.sleep(self.interval)


def main():
    import sys
    if not sys.stdout.isatty():          # started at login: keep a log instead
        log = open(os.path.join(STATE, "watch.log"), "a", buffering=1)
        sys.stdout = sys.stderr = log
    scrub_old_copies()
    Watcher().run()
