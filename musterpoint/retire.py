"""Is an old session safe to retire? Facts only, read from its conversation, its files
and git: nothing is changed, and no model is asked."""

import json
import os
import subprocess
import time

from . import core

BIG = 300 * 1024 * 1024
TEMP = ("/tmp/", "/var/tmp/", "/dev/shm/")
EDITS = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path",
         "NotebookEdit": "notebook_path"}


def files_written(path):
    """{file: time of the last change} for files this session wrote with edit tools."""
    out = {}
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        fh.seek(max(0, size - BIG))
        for raw in fh:
            if b'"tool_use"' not in raw:
                continue
            try:
                e = json.loads(raw)
            except ValueError:
                continue
            m = e.get("message") if isinstance(e, dict) else None
            for b in (m.get("content") if isinstance(m, dict) else None) or []:
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in EDITS:
                    f = (b.get("input") or {}).get(EDITS[b["name"]])
                    if isinstance(f, str) and f.startswith("/"):
                        out[f] = e.get("timestamp", "")
    return out, size > BIG


def _git(folder, *args):
    # optional locks off: looking must never touch the repository
    r = subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True, timeout=15,
                       env=dict(os.environ, GIT_OPTIONAL_LOCKS="0", LC_ALL="C"))
    return r.stdout.strip() if r.returncode == 0 else None


def check(s, sessions, live, st=None):
    """{"verdict": "clear" | "not yet" | "look first", "facts": [(mark, text)]}"""
    st = st or core.load_state()
    facts = []
    if s.get("agent", "claude") != "claude":
        return {"verdict": "look first", "facts": [("?", "Only Claude sessions can be checked so "
                                                    "far. Nothing about this one was looked at.")]}
    bad = lambda t: facts.append(("no", t))
    ok = lambda t: facts.append(("ok", t))
    maybe = lambda t: facts.append(("?", t))
    if s["id"] in live:
        bad("It is open right now.")
    rec, stale = core.cached_summary(s)
    if not rec:
        maybe("No summary yet, so unfinished work can't be listed. Summarise it first.")
    else:
        left = core.real_items(rec["summary"].get("outstanding"))
        wait = core.waiting_items(s, st)
        (maybe if left else ok)(f"{len(left)} unfinished: " + "; ".join(left)[:300] if left
                                else "Nothing unfinished in its summary.")
        (bad if wait else ok)(f"{len(wait)} waiting on you: " + "; ".join(wait)[:300] if wait
                              else "Nothing waiting on you.")
        if stale:
            maybe("Its summary is older than the session. Summarise it again to be sure.")
    pend = [c for c in st["claims"].values() if c["sid"] == s["id"]
            and c["state"] in ("queued", "sending", "asked", "not_done")]
    if pend:
        bad(f"{len(pend)} of your answers or checks are still open.")
    if s["id"] in st["handovers"]:
        bad("Its handover is still being written.")
    try:
        files, cut = files_written(s["path"])
    except OSError as e:
        files, cut = {}, False
        maybe(f"Its conversation couldn't be read: {e}")
    files = {os.path.realpath(f): t for f, t in files.items()}      # through linked folders
    gone = [f for f in files if not os.path.exists(f)]
    tmp = [f for f in files if f.startswith(TEMP) and f not in gone]
    if tmp:
        bad(f"{len(tmp)} of its files are in temporary folders and could vanish: "
            + ", ".join(core.short_dir(f) for f in tmp[:4]))
    if gone:
        maybe(f"{len(gone)} files it wrote are no longer there (moved, deleted, or a drive is "
              "unplugged): " + ", ".join(core.short_dir(f) for f in gone[:4]))
    there = [f for f in files if f not in tmp and f not in gone]
    if there:
        ok(f"{len(there)} files it wrote are still in place.")
    if not files:
        maybe("It wrote no files with the edit tools, so anything it worked out may exist only in "
              "the conversation.")
    if cut:
        maybe("It is very long: only its most recent part was checked for files.")
    tops = set()
    for folder in {os.path.dirname(f) for f in there} | {s.get("cwd") or ""}:
        if folder and os.path.isdir(folder) and len(tops) < 12:
            try:
                top = _git(folder, "rev-parse", "--show-toplevel")
            except (OSError, subprocess.TimeoutExpired):
                top = None
            if top:
                tops.add(top)
    for top in sorted(tops):
        try:
            mine = [os.path.relpath(f, top) for f in there if f.startswith(top + "/")]
            kept, dirty, odd = set(), "", False
            for n in range(0, len(mine), 200):        # a command line holds only so many names
                some = mine[n:n + 200]
                k = _git(top, "ls-files", "-z", "--", *some)
                d = _git(top, "status", "--porcelain", "--", *some)
                odd = odd or k is None or d is None
                kept |= set((k or "").split("\0"))
                dirty += (d or "") + "\n" if d else ""
            loose = [m for m in mine if m not in kept]
            if odd:
                maybe(f"{core.short_dir(top)}: git couldn't check all of its files.")
            ahead = _git(top, "rev-list", "--count", "@{u}..HEAD")
        except (OSError, subprocess.TimeoutExpired):
            maybe(f"{core.short_dir(top)}: git didn't answer.")
            continue
        if loose:
            bad(f"{core.short_dir(top)}: {len(loose)} of its files aren't in git at all (new or "
                "ignored): " + ", ".join(loose[:4]))
        if dirty:
            bad(f"{core.short_dir(top)}: {len(dirty.splitlines())} of its files aren't committed.")
        if ahead is None:
            maybe(f"{core.short_dir(top)}: no backup copy (remote) is set for this branch.")
        elif ahead != "0":
            maybe(f"{core.short_dir(top)}: {ahead} commits haven't been pushed.")
        elif not dirty and not loose and mine and not odd:
            ok(f"{core.short_dir(top)}: its files are committed and pushed (as last seen here).")
    later = [x for x in sessions if x["id"] != s["id"] and x.get("cwd") == s.get("cwd")
             and x["mtime"] > s["mtime"] + 3600 and not core.is_small(x)]
    if later and s.get("cwd") != core.HOME:
        maybe(f"{len(later)} newer session(s) in the same folder, e.g. “{later[0]['title'][:50]}”. "
              "That doesn't prove they carried this work on.")
    days = (time.time() - s["mtime"]) / 86400
    (ok if days >= 14 else maybe)(f"Last used {core.ago(s['mtime'])}.")
    marks = {m for m, _t in facts}
    return {"verdict": "not yet" if "no" in marks else "look first" if "?" in marks else "clear",
            "facts": facts}
