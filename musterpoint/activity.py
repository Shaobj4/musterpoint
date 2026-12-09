"""What a session is doing now, and the files it has made, read from its conversation."""

import calendar
import json
import os
import re
import time

from . import core

TAIL = 1_500_000
WRITES = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path",
          "NotebookEdit": "notebook_path"}
PATCH = re.compile(r"^\*\*\* (?:Add|Update) File: (.{1,300})$", re.M)
_now, _files = {}, {}


def _secs(ts):
    try:
        return calendar.timegm(time.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return 0


def span(secs):
    secs = max(0, int(secs))
    return f"{secs} s" if secs < 60 else f"{secs // 60} min {secs % 60:02d} s" if secs < 3600 \
        else f"{secs // 3600} h {secs % 3600 // 60:02d} min"


def current(s):
    """{"step": what the newest unfinished step is, "since": when it began, "cwd"}."""
    try:
        st = os.stat(s["path"])
    except OSError:
        return {"step": "", "since": 0, "cwd": ""}
    key = (st.st_size, st.st_mtime_ns)
    if _now.get(s["path"], (None,))[0] == key:
        return _now[s["path"]][1]
    with open(s["path"], "rb") as fh:
        fh.seek(max(0, st.st_size - TAIL))
        lines = fh.read().splitlines()
    open_, cwd = {}, ""
    for raw in lines:
        if b'"tool_use"' not in raw and b'"tool_result"' not in raw and b'"cwd"' not in raw \
                and b'"user"' not in raw:
            continue
        try:
            e = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("isSidechain") or e.get("type") not in ("user", "assistant"):
            continue
        cwd = e.get("cwd") or cwd
        if core._prompt_text(e):
            open_.clear()                            # a new message: older steps are over
        c = (e.get("message") or {}).get("content") if isinstance(e.get("message"), dict) else None
        for b in c if isinstance(c, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use" and b.get("id"):
                i = b.get("input") if isinstance(b.get("input"), dict) else {}
                f = i.get(WRITES.get(b.get("name"), "file_path"))
                what = f"{b.get('name', 'step')} — {os.path.basename(f)}" if isinstance(f, str) and f \
                    and not i.get("description") else core._tool_line(b.get("name", "step"), i)
                open_[b["id"]] = (what,
                                  _secs(e.get("timestamp")))
            elif b.get("type") == "tool_result":
                open_.pop(b.get("tool_use_id"), None)
    step, since = list(open_.values())[-1] if open_ else ("", 0)
    out = {"step": step, "since": since, "cwd": cwd}
    _now[s["path"]] = (key, out)
    if len(_now) > 400:
        _now.clear()
    return out


def line(s, lv):
    """One line for a working session, or ""."""
    if not lv or lv.get("status") not in core.WORKING:
        return ""
    c, now = current(s), time.time()
    what = c["step"] or "Thinking or writing"
    if c["step"] and c["since"]:
        what += f" ({span(now - c['since'])})"
    began = (lv.get("since") or 0) / 1000
    if began:
        what += f" · working for {span(now - began)}"
    where = core.short_dir(c["cwd"] or s.get("cwd") or "")
    return what + (f" · in {where}" if where else "")


def _whole_lines(path, start):
    """Complete lines from start on, one at a time (some files are gigabytes)."""
    with open(path, "rb") as fh:
        fh.seek(start)
        for raw in fh:
            if not raw.endswith(b"\n"):
                return
            yield raw


def files(s):
    """[(path, when)] this session made, changed or sent, newest first. Files made only by
    commands aren't recorded, so they can't be listed."""
    path = s["path"]
    try:
        size = os.path.getsize(path)
    except OSError:
        return []
    old_size, found = _files.get(path, (0, {}))
    if size < old_size or (s.get("agent") and size != old_size):
        old_size, found = 0, {}
    found = dict(found)
    if size > old_size:
        end = 0
        for raw in _whole_lines(path, old_size):
            end += len(raw)
            if b'"tool_use"' not in raw:
                continue
            e = core.record(raw)
            if e is None:
                continue
            ts = _secs(e.get("timestamp"))
            c = (e.get("message") or {}).get("content") if isinstance(e.get("message"), dict) else None
            for b in c if isinstance(c, list) else []:
                if not isinstance(b, dict) or b.get("type") != "tool_use":
                    continue
                i = b.get("input") if isinstance(b.get("input"), dict) else {}
                names = [i.get(WRITES[b["name"]])] if b.get("name") in WRITES else \
                    i.get("files") if b.get("name") == "SendUserFile" else \
                    PATCH.findall(str(i.get("command") or "")) if s.get("agent") else []
                for n in names if isinstance(names, list) else []:
                    if not isinstance(n, str) or not n:
                        continue
                    n = os.path.expanduser(n)
                    if not os.path.isabs(n):
                        n = os.path.join(e.get("cwd") or s.get("cwd") or "/", n)
                    found[os.path.normpath(n)] = ts
        _files[path] = (old_size + end, found)
        if len(_files) > 60:
            _files.clear()
    return sorted(found.items(), key=lambda kv: kv[1], reverse=True)
