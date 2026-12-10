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
            out["credits"] = "usage credits on" if facts["hasExtraUsageEnabled"] else "usage credits off"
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
    files = sorted(glob.glob(os.path.join(os.environ.get("CODEX_HOME", os.path.join(HOME, ".codex")),
                                          "sessions", "*", "*", "*", "rollout-*.jsonl")),
                   key=lambda f: os.path.getmtime(f), reverse=True)[:15]
    newest = {}
    for f in files:
        key = ("codex", f, os.path.getmtime(f))
        if key not in _cache:
            got = {}
            try:
                with open(f, "rb") as fh:
                    for raw in fh:
                        if b'"rate_limits"' not in raw:
                            continue
                        try:
                            e = json.loads(raw)
                        except ValueError:
                            continue
                        r = (e.get("payload") or {}).get("rate_limits") or {}
                        if isinstance(r, dict):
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
                    out["notes"].append(f"{_window_name(w.get('window_minutes'))}: reset since your last Codex use "
                                        f"(it was {float(w['used_percent']):.0f}% then)")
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
OC_DB = os.path.join(HOME, ".local", "share", "opencode", "opencode.db")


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
           "models": [], "billing": None, "source": "OpenCode's database"}
    got = _cache.get("oc-limits")
    if (ask or _oc_server_running()) and os.path.exists(OPENCODE) and (
            ask or not got or time.time() - got[0] > 600):
        try:
            r = subprocess.run([OPENCODE, "api", "GET", "/api/experimental/usage/limits"], capture_output=True,
                               text=True, timeout=30, cwd=HOME)
            d = json.loads(r.stdout).get("data") or {}
            _cache["oc-limits"] = got = (time.time(), d)
        except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
            pass
    if got:
        at, d = got
        go = d.get("go") or {}
        for key, name in (("rolling", "5-hour"), ("weekly", "Weekly"), ("monthly", "Monthly")):
            w = go.get(key) or {}
            if w.get("percent") is not None:
                out["windows"].append({"name": name, "percent": float(w["percent"]),
                                       "resets": _ts(w.get("resetsAt")), "as_of": at, "limited": w.get("limited")})
        if go:
            out["plan"] = "Go"
            m = _ts((go.get("monthly") or {}).get("resetsAt"))
            out["billing"] = m
        url = (d.get("workspace") or {}).get("usageURL")
        out["link"] = url if isinstance(url, str) and url.startswith("https://opencode.ai/") else ""
        out["source"] = "OpenCode's own server (its sign-in), OpenCode's database"
    out["models"] = _oc_models()
    return out


def _oc_models(days=7):
    """[(model, tokens, list-price cost $, replies)] for the last days, from OpenCode's database."""
    if not os.path.exists(OC_DB):
        return []
    key = ("oc-models", os.path.getmtime(OC_DB) // 60)
    if key in _cache:
        return _cache[key]
    agg = {}
    try:
        c = sqlite3.connect(f"file:{OC_DB}?mode=ro", uri=True, timeout=2)
        since = (time.time() - days * 86400) * 1000
        for (data,) in c.execute("select data from session_message where type='assistant' and time_created > ?",
                                 (since,)):
            try:
                d = json.loads(data)
            except ValueError:
                continue
            m = d.get("model") or {}
            if not isinstance(m, dict):
                continue
            k = f"{m.get('providerID')}/{m.get('id')}"
            t = d.get("tokens") or {}
            a = agg.setdefault(k, [0, 0.0, 0])
            a[0] += (t.get("input") or 0) + (t.get("output") or 0)
            a[1] += d.get("cost") or 0
            a[2] += 1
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
        if cand > today:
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
    out = [claude(sessions)]
    for t in (codex(), opencode(ask_opencode)):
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
