"""Plan limits, credits and billing days for each coding tool, from what each tool writes on
this computer. No password, token or sign-in is ever read or sent anywhere by Musterpoint.

  Claude Code  limit hits written into its conversations ("You've hit your Fable limit · resets
               …"), plan facts from ~/.claude.json, and, if you add Musterpoint's status line
               script, the live weekly and 5-hour use Claude hands it after every reply
  Codex        the newest rate-limit reading in ~/.codex/sessions (weekly / 5-hour use, reset
               time, credits), as of your last Codex use
  OpenCode     allowance used and reset times from OpenCode's own local server (it asks with its
               own sign-in), and tokens and list-price cost per model from its database

Billing days are the ones you type in once; OpenCode Go's comes from its monthly reset.
"""

import calendar
import datetime as dt
import glob
import json
import os
import re
import shlex
import sqlite3
import subprocess
import time

from . import config, core

HOME = core.HOME
CLAUDE_LIVE = os.path.join(core.STATE, "claude-limits.json")   # written by the status line script
_cache = {}


def _window_name(minutes):
    return {300: "5-hour", 10080: "Weekly", 43200: "Monthly"}.get(int(minutes or 0),
                                                               f"{int(minutes or 0) // 60}-hour")


def _ts(x):
    """Seconds since 1970 from seconds or milliseconds (or None)."""
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x / 1000 if x > 1e11 else x


# ---- Claude Code ---------------------------------------------------------------------------

PLAN_KEYS = ("organizationType", "organizationRateLimitTier", "billingType", "hasExtraUsageEnabled",
             "subscriptionType")
HIT = re.compile(r"(?:You've hit|You have hit|You've reached) your ([\w .-]*?)limit(?:\s*[·∙-]\s*resets\s+([^\n]+))?",
                 re.I)


def claude(sessions):
    out = {"tool": "claude", "name": "Claude Code", "windows": [], "hits": [], "plan": "", "credits": None,
           "source": "conversations, ~/.claude.json"}
    try:
        with open(os.path.join(HOME, ".claude.json")) as fh:
            acct = (json.load(fh) or {}).get("oauthAccount") or {}
        facts = {k: acct.get(k) for k in PLAN_KEYS if k in acct}   # nothing else is read
        tier = str(facts.get("organizationRateLimitTier") or facts.get("organizationType") or "")
        out["plan"] = tier.replace("default_", "").replace("claude_", "").replace("_", " ").strip().title()
        if "hasExtraUsageEnabled" in facts:
            out["credits"] = ("extra usage (pay as you go) is on" if facts["hasExtraUsageEnabled"]
                              else "extra usage (pay as you go) is off")
    except (OSError, ValueError, AttributeError):
        pass
    live = _read_json(CLAUDE_LIVE)
    if live and time.time() - (live.get("captured_at") or 0) < 6 * 3600:
        for key, name in (("five_hour", "5-hour"), ("seven_day", "Weekly")):
            w = (live.get("rate_limits") or {}).get(key) or {}
            if w.get("used_percentage") is not None and (_ts(w.get("resets_at")) or 0) > time.time():
                out["windows"].append({"name": name, "percent": float(w["used_percentage"]),
                                       "resets": _ts(w.get("resets_at")), "as_of": live["captured_at"]})
        out["source"] = "Claude's status line (live), conversations, ~/.claude.json"
    out["hits"] = _claude_hits(sessions)
    return out


def _claude_hits(sessions, days=8):
    """The newest limit hit of each kind in your recent conversations."""
    since = time.time() - days * 86400
    found = {}
    for s in sessions:
        if s.get("mtime", 0) < since or not str(s.get("path", "")).endswith(".jsonl"):
            continue
        key = ("claude-hits", s["path"], s.get("mtime"), s.get("size"))
        if key not in _cache:
            hits = []
            try:
                size = os.path.getsize(s["path"])
                with open(s["path"], "rb") as fh:
                    fh.seek(max(0, size - 4 * 2**20))
                    for raw in fh:
                        if b"isApiErrorMessage" not in raw or b"limit" not in raw:
                            continue
                        try:
                            e = json.loads(raw)
                        except ValueError:
                            continue
                        if e.get("error") != "rate_limit" and not e.get("isApiErrorMessage"):
                            continue
                        text = " ".join(c.get("text", "") for c in (e.get("message") or {}).get("content") or []
                                        if isinstance(c, dict))
                        m = HIT.search(text)
                        if m:
                            when = _iso(e.get("timestamp", ""))
                            hits.append({"kind": (m[1].strip() or "usage").capitalize() + " limit",
                                         "resets": re.split(r"\.\s|\s/", (m[2] or "").strip())[0].rstrip("."),
                                         "at": when})
            except OSError:
                pass
            _cache[key] = hits
        for h in _cache[key]:
            if h["at"] and (h["kind"] not in found or h["at"] > found[h["kind"]]["at"]):
                found[h["kind"]] = h
    return sorted(found.values(), key=lambda h: -h["at"])


def _iso(ts):
    try:
        return calendar.timegm(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, TypeError):
        return None


# ---- Codex ---------------------------------------------------------------------------------

def codex():
    out = {"tool": "codex", "name": "Codex", "windows": [], "hits": [], "plan": "", "credits": None,
           "notes": [], "source": "~/.codex/sessions"}
    def mtime(f):
        try:
            return os.path.getmtime(f)
        except OSError:
            return 0
    files = sorted(glob.glob(os.path.join(os.environ.get("CODEX_HOME", os.path.join(HOME, ".codex")),
                                          "sessions", "*", "*", "*", "rollout-*.jsonl")), key=mtime, reverse=True)[:15]
    newest = {}
    for f in files:
        key = ("codex", f, mtime(f))
        if key not in _cache:
            got = {}
            try:
                with open(f, "rb") as fh:
                    fh.seek(max(0, os.path.getsize(f) - 4 * 2**20))
                    for raw in fh:
                        if b'"rate_limits"' not in raw:
                            continue
                        try:
                            e = json.loads(raw)
                        except ValueError:
                            continue
                        r = ((e.get("payload") or {}) if isinstance(e, dict) else {}).get("rate_limits") or {}
                        if isinstance(r, dict) and isinstance(e.get("payload"), dict):
                            got[r.get("limit_id") or "codex"] = (_iso(e.get("timestamp", "")) or 0, r)
            except OSError:
                pass
            _cache[key] = got
        for lid, (at, r) in _cache[key].items():
            if lid not in newest or at > newest[lid][0]:
                newest[lid] = (at, r)
    for lid, (at, r) in sorted(newest.items(), key=lambda x: x[0] != "codex"):
        out["plan"] = out["plan"] or str(r.get("plan_type") or "").title()
        for k in ("primary", "secondary"):
            w = r.get(k)
            if isinstance(w, dict) and w.get("used_percent") is not None:
                resets = _ts(w.get("resets_at"))
                if resets and resets < time.time():   # that window has reset since this reading
                    mins = int(w.get("window_minutes") or 0)
                    used_since = any(mtime(f) > resets for f in files)
                    if mins and not used_since:       # no Codex use since the reset: it is at 0%, for sure
                        nxt = resets
                        while nxt <= time.time():
                            nxt += mins * 60
                        out["windows"].append({"name": _window_name(mins), "percent": 0.0, "resets": nxt,
                                               "as_of": time.time(), "fresh": True})
                        out["notes"].append(f"{_window_name(mins)}: started again; no Codex use since it reset "
                                            f"(it was {float(w['used_percent']):.0f}% before)")
                    else:
                        out["notes"].append(f"{_window_name(mins)}: reset since this reading; use Codex once "
                                            "for a new one")
                    continue
                out["windows"].append({"name": _window_name(w.get("window_minutes")) + ("" if lid == "codex" else f" ({lid})"),
                                       "percent": float(w["used_percent"]), "resets": resets, "as_of": at})
        c = r.get("credits")
        if isinstance(c, dict) and out["credits"] is None:
            out["credits"] = ("unlimited credits" if c.get("unlimited") else
                              f"credits: {c.get('balance')}" if c.get("has_credits") else "no credits")
    return out if files else None


# ---- OpenCode ------------------------------------------------------------------------------

OPENCODE = os.path.join(HOME, ".opencode", "bin", "opencode")
OC_DB = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local", "share"),
                     "opencode", "opencode.db")


def _oc_server_running():
    try:
        r = subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", "opencode serve --service"],
                           capture_output=True, text=True, timeout=4)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def opencode(ask=False):
    """ask: also ask OpenCode's local server for the allowance (only if it is already running, or
    you pressed Refresh: asking starts it)."""
    if not (os.path.exists(OPENCODE) or os.path.exists(OC_DB)):
        return None
    out = {"tool": "opencode", "name": "OpenCode", "windows": [], "hits": [], "plan": "", "credits": None,
           "models": [], "billing": None, "notes": [], "source": "OpenCode's database"}
    got = _cache.get("oc-limits")
    if (ask or _oc_server_running()) and os.path.exists(OPENCODE) and (
            ask or not got or time.time() - got[0] > 600):
        try:
            r = subprocess.run([OPENCODE, "api", "GET", "/api/experimental/usage/limits"], capture_output=True,
                               text=True, timeout=30, cwd=HOME)
            d = json.loads(r.stdout).get("data") or {}
            if isinstance(d, dict):
                _cache["oc-limits"] = got = (time.time(), d)
        except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
            pass
    if got:
        at, d = got
        go = d.get("go") or {}
        for key, name in (("rolling", "5-hour"), ("weekly", "Weekly"), ("monthly", "Monthly")):
            w = go.get(key) or {}
            if not isinstance(w, dict) or not isinstance(w.get("percent"), (int, float)):
                continue
            resets = _ts(w.get("resetsAt"))
            if resets and resets < time.time():
                out["notes"].append(f"{name}: reset since this reading (press Refresh for a new one)")
                continue
            out["windows"].append({"name": name, "percent": float(w["percent"]), "resets": resets, "as_of": at,
                                   "limited": w.get("limited")})
        if go:
            out["plan"] = "Go"
            m = _ts((go.get("monthly") or {}).get("resetsAt"))
            out["billing"] = m if m and m > time.time() else None
        url = (d.get("workspace") or {}).get("usageURL")
        out["link"] = url if isinstance(url, str) and url.startswith("https://opencode.ai/") else ""
        out["source"] = "OpenCode's own local service (with its own sign-in), OpenCode's database"
    out["models"] = _oc_models(fresh=ask)
    return out


def _oc_models(days=7, fresh=False):
    """[(model, tokens, recorded cost $, replies, cached tokens)] for the last days, from OpenCode's database."""
    if not os.path.exists(OC_DB):
        return []
    sig = []
    for f in (OC_DB, OC_DB + "-wal"):              # new replies often land in the -wal file first
        try:
            st = os.stat(f)
            sig.append((st.st_mtime_ns, st.st_size))
        except OSError:
            sig.append(None)
    key = ("oc-models", tuple(sig))
    if key in _cache and not fresh:
        return _cache[key]
    agg = {}
    try:
        c = sqlite3.connect(f"file:{OC_DB}?mode=ro", uri=True, timeout=2)
        since = (time.time() - days * 86400) * 1000
        for (data,) in c.execute("select data from session_message where type='assistant' and time_created > ?",
                                 (since,)):
            try:
                d = json.loads(data)
            except (ValueError, TypeError):
                continue
            m = d.get("model") if isinstance(d, dict) else None
            if not isinstance(m, dict):
                continue
            k = f"{m.get('providerID')}/{m.get('id')}"
            t = d.get("tokens") if isinstance(d.get("tokens"), dict) else {}
            num = lambda x: x if isinstance(x, (int, float)) else 0
            cache = t.get("cache") if isinstance(t.get("cache"), dict) else {}
            cached = num(cache.get("read")) + num(cache.get("write"))
            a = agg.setdefault(k, [0, 0.0, 0, 0])
            a[0] += num(t.get("input")) + num(t.get("output")) + num(t.get("reasoning")) + cached
            a[1] += num(d.get("cost"))
            a[2] += 1
            a[3] += cached
        c.close()
    except sqlite3.Error:
        return []
    res = sorted(((k, *v) for k, v in agg.items()), key=lambda x: (-x[2], -x[1]))
    _cache[key] = res
    return res


# ---- billing days --------------------------------------------------------------------------

def billing_day(tool):
    d = (config.CFG.get("billing_days") or {}).get(tool)
    return d if isinstance(d, int) and 1 <= d <= 31 else None


def next_billing(day, now=None):
    """The next date (a datetime.date) with that day of the month (the last day if the month is short)."""
    today = dt.date.fromtimestamp(now or time.time())
    y, m = today.year, today.month
    for _ in range(2):
        last = calendar.monthrange(y, m)[1]
        cand = dt.date(y, m, min(day, last))
        if cand >= today:
            return cand
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return dt.date(y, m, min(day, calendar.monthrange(y, m)[1]))


def set_billing_day(tool, day):
    days = dict(config.CFG.get("billing_days") or {})
    if day:
        days[tool] = int(day)
    else:
        days.pop(tool, None)
    problem = config.put("billing_days", days)
    if not problem:
        config.CFG["billing_days"] = days             # the open window sees it straight away
    return problem


# ---- live Claude limits through Claude Code's status line --------------------------------

CLAUDE_SETTINGS = os.path.join(HOME, ".claude", "settings.json")
STATUSLINE = os.path.join(HOME, ".local", "bin", "musterpoint-statusline")


def statusline_state():
    """"ours", "other" (someone else's status line is set up) or "none"."""
    d = _read_json(CLAUDE_SETTINGS) or {}
    sl = d.get("statusLine")
    if not sl:
        return "none"
    return "ours" if isinstance(sl, dict) and str(sl.get("command", "")) in (STATUSLINE, shlex.quote(STATUSLINE)) \
        else "other"


def edit_claude_settings(change):
    """Change Claude Code's settings file safely. change(settings) edits the dict in place and returns a
    problem, "" to go on, or None for "nothing to do". A backup is kept the first time; nothing is
    written if the file changed meanwhile; a linked settings file stays linked. Returns a problem or ""."""
    import fcntl
    core._private_dir(core.STATE)
    with open(os.path.join(core.STATE, "claude-settings.lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)                # two Musterpoint windows never write it at once
        return _edit_claude_settings(change)


def _edit_claude_settings(change):
    real = os.path.realpath(CLAUDE_SETTINGS)
    try:
        with open(real) as fh:
            text = fh.read()
        d = json.loads(text) if text.strip() else {}
    except FileNotFoundError:
        text, d = "", {}
    except (OSError, ValueError) as e:
        return f"Claude's settings file can't be read ({e}), so it was left alone"
    if not isinstance(d, dict):
        return "Claude's settings file isn't a list of settings, so it was left alone"
    problem = change(d)
    if problem is None:
        return ""
    if problem:
        return problem
    try:
        backup = CLAUDE_SETTINGS + ".before-musterpoint"
        if text and not os.path.exists(backup):
            core.atomic_write(backup, text, mode=0o600, safe=True)
        os.makedirs(os.path.dirname(real), exist_ok=True)
        try:
            with open(real) as fh:
                now = fh.read()
        except FileNotFoundError:
            now = ""
        if now != text:                                  # Claude changed it meanwhile: never overwrite that
            return "Claude's settings changed just now; nothing was written, try again"
        core.atomic_write(real, json.dumps(d, indent=2) + "\n", safe=True)
    except OSError as e:
        return f"Claude's settings couldn't be saved ({e})"
    return ""


def set_statusline(on):
    """Add or remove Musterpoint's status line in Claude Code's settings. Returns a problem or "".
    Someone else's status line is never replaced or removed."""
    def change(d):
        sl = d.get("statusLine")
        ours = isinstance(sl, dict) and str(sl.get("command", "")) in (STATUSLINE, shlex.quote(STATUSLINE))
        if on:
            if sl and not ours:
                return "Claude already has another status line; it was left as it is"
            if ours:
                return None
            d["statusLine"] = {"type": "command", "command": shlex.quote(STATUSLINE), "padding": 0}
            return ""
        if not ours:
            return None
        d.pop("statusLine", None)
        return ""
    return edit_claude_settings(change)


PERM_HOOK = os.path.join(HOME, ".local", "bin", "musterpoint-permission-hook")


def _is_our_hook(h):
    return isinstance(h, dict) and str(h.get("command", "")) in (PERM_HOOK, shlex.quote(PERM_HOOK))


def permission_hook_state():
    d = _read_json(CLAUDE_SETTINGS) or {}
    groups = ((d.get("hooks") or {}).get("PermissionRequest") or []) if isinstance(d.get("hooks"), dict) else []
    return any(_is_our_hook(h) for g in groups if isinstance(g, dict) for h in (g.get("hooks") or []))


def set_permission_hook(on):
    """Add or remove Musterpoint's PermissionRequest hook, leaving every other hook as it is."""
    def change(d):
        hooks = d.setdefault("hooks", {})
        if not isinstance(hooks, dict):
            return "Claude's hooks setting isn't in the usual form, so it was left alone"
        groups = hooks.get("PermissionRequest") or []
        if not isinstance(groups, list):
            return "Claude's permission hooks aren't in the usual form, so they were left alone"
        have = any(_is_our_hook(h) for g in groups if isinstance(g, dict) for h in (g.get("hooks") or []))
        if on:
            if have:
                return None
            groups.append({"hooks": [{"type": "command", "command": shlex.quote(PERM_HOOK), "timeout": 10}]})
            hooks["PermissionRequest"] = groups
            return ""
        if not have:
            return None
        kept = []
        for g in groups:
            if isinstance(g, dict) and isinstance(g.get("hooks"), list):
                g = dict(g, hooks=[h for h in g["hooks"] if not _is_our_hook(h)])
                if not g["hooks"]:
                    continue
            kept.append(g)
        if kept:
            hooks["PermissionRequest"] = kept
        else:
            hooks.pop("PermissionRequest", None)
        return ""
    problem = edit_claude_settings(change)
    if not problem:
        import fcntl
        import shutil
        core._private_dir(core.STATE)
        with open(os.path.join(core.STATE, "permissions.lock"), "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)            # the hook can't write while this changes
            mark = os.path.join(core.STATE, "permissions.on")
            if on:
                open(mark, "w").close()
            else:                                     # off: nothing more is noted, and what was noted goes
                if os.path.exists(mark):
                    os.remove(mark)
                shutil.rmtree(os.path.join(core.STATE, "permissions"), ignore_errors=True)
    return problem


BILLING_PAGES = {"claude": "https://claude.ai/settings/billing",
                 "codex": "https://chatgpt.com/#settings/Account",
                 "opencode": "https://opencode.ai/console"}


def _read_json(path):
    try:
        with open(path) as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def all_tools(sessions, ask_opencode=False):
    """One card's worth of facts per tool that is installed here."""
    out = []
    for name, read in (("Claude Code", lambda: claude(sessions)), ("Codex", codex),
                       ("OpenCode", lambda: opencode(ask_opencode))):
        try:
            t = read()
        except Exception as e:                        # an odd file: say so on that card only
            t = {"tool": name.split()[0].lower(), "name": name, "windows": [], "hits": [], "plan": "",
                 "credits": None, "notes": [f"couldn't be read just now ({e})"], "source": "—"}
        if t:
            out.append(t)
    for t in out:
        day = billing_day(t["tool"])
        if day:
            t["billing"] = time.mktime(next_billing(day).timetuple())
            t["billing_from"] = "you"
        elif t.get("billing"):
            t["billing_from"] = "OpenCode"
    return out
