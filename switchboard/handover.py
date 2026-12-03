"""Hand over and continue: a session writes everything down, then part 2 opens.

1. start():  ask the session (by typing into it, or by reopening it if it is closed)
             to write a full handover file.
2. ready():  the file is complete: its last line is the END marker and every section
             is there. A half-written file never counts.
3. go_on():  open part 2 in the same folder with the same model, effort and permission
             mode, told to read the handover and the old transcript first.

The old session is never closed or changed.
"""

import fcntl
import json
import os
import re
import subprocess
import time

from . import core

DIR = os.path.join(core.HOME, ".local", "share", "switchboard", "handovers")
END = "END OF HANDOVER"
SECTIONS = ["Asked for", "Decided and why", "Done", "Not finished",
            "Waiting on the user", "Warnings"]
TAIL = 4 * 1024 * 1024
SETTLE = 2                        # seconds
QUIET = 30                        # seconds without a change before a file counts as final
# How a transcript names a permission mode -> the option that sets it. Skipping every
# permission check is never carried over without you choosing it again.
MODES = {"default": "manual", "manual": "manual", "plan": "plan", "auto": "auto",
         "acceptEdits": "acceptEdits", "dontAsk": "dontAsk"}


def settings_of(path):
    """The model, effort and permission mode last used in a transcript."""
    out = {"model": "", "effort": "", "permission": ""}
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            for e in core._lines(fh, max(0, size - TAIL), TAIL):
                if e.get("type") == "assistant" and not e.get("isSidechain"):
                    m = (e.get("message") or {}).get("model") or ""
                    if m and not m.startswith("<"):
                        out["model"] = m
                    if e.get("effort") in core.EFFORTS:
                        out["effort"] = e["effort"]
                if e.get("permissionMode") and not e.get("isSidechain"):
                    out["permission"] = MODES.get(e["permissionMode"], "")
    except OSError:
        pass
    return out


def new_file(s):
    core._private_dir(DIR)
    name = re.sub(r"[^A-Za-z0-9]+", "-", s["title"])[:50].strip("-").lower() or "session"
    return os.path.join(DIR, f"{time.strftime('%Y-%m-%d-%H%M%S')}-{name}-{s['id'][:8]}.md")


def request_text(path):
    return (f"Please write a complete handover of this session to {path} so a new session can "
            "continue with nothing lost. Use these Markdown headings: "
            + "; ".join(SECTIONS) + ". Put in every request, decision, reason, file path, "
            "command, test result and open question, in full detail, and keep the user's own "
            "words where they matter. Leave out passwords and keys. Then check it against the "
            f"conversation and add what is missing. Make the last line exactly: {END}. "
            "Then stop, and do no other work.")


def _inside(pid, top):
    """Is process pid the process top, or started (at any depth) by it?"""
    for _ in range(40):
        if pid == top:
            return True
        if pid <= 1:
            return False
        try:
            with open(f"/proc/{pid}/stat") as fh:
                pid = int(fh.read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return False
    return False


def type_into(lv, text):
    """Type one line into an open session and press Enter. Returns (ok, message). Only one
    message at a time goes into a terminal, whichever window or thread sends it."""
    if lv.get("kind") == "agent":
        return False, "messages can only be sent to Claude sessions so far"
    pane = core._pane(lv)
    if not pane:
        return False, "it runs in a plain terminal tab, so Switchboard can't type into it"
    core._private_dir(core.STATE)
    with open(os.path.join(core.STATE, "typing-" + re.sub(r"\W", "", pane) + ".lock"), "w") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False, "another message is being typed into it; try again in a moment"
        now = next((v for v in core.live_sessions().values() if v["pid"] == lv["pid"]), None)
        ok, msg = _type(dict(lv, status=now["status"]) if now else lv, pane, text)
        if ok:
            time.sleep(SETTLE)                        # let its status change before the next one
        return ok, msg


def _type(lv, pane, text):
    if lv["status"] in core.WORKING:
        return False, "it is busy working; try again when it has finished"
    if lv["status"] == "waiting" or not core._box_empty(pane):
        return False, "it is asking you something, or its input box isn't empty; nothing typed"
    # One plain line: control characters would act as key presses.
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    q = subprocess.run(["tmux", "display-message", "-p", "-t", pane,
                        "#{pane_in_mode} #{pane_pid}"], capture_output=True, text=True).stdout.split()
    if len(q) != 2 or not q[1].isdigit():
        return False, "its terminal couldn't be found"
    if q[0] != "0":
        return False, "its window is scrolled up; scroll to the bottom first"
    if not _inside(lv["pid"], int(q[1])):
        return False, "its terminal belongs to something else; nothing typed"
    r = subprocess.run(["tmux", "send-keys", "-t", pane, "-l", "--", text])
    if r.returncode:
        return False, "the terminal didn't accept the text"
    time.sleep(1.0)
    squash = lambda t: "".join(t.split())
    seen = squash(core._screen(pane))
    if squash(text)[-24:] not in seen and "[Pastedtext" not in seen:
        return False, "the text didn't arrive whole, so Enter was not pressed; look at its window"
    subprocess.run(["tmux", "send-keys", "-t", pane, "Enter"])
    return True, "asked"


def start(s, live=None):
    """Ask for the handover. Returns (ok, message, handover file)."""
    if not core.SESSION_ID.match(s.get("id", "")):
        return False, "not a valid session id", ""
    from . import agents
    no = agents.claude_only(s, "Hand over")
    if no:
        return False, no, ""
    path = new_file(s)
    lv = (core.live_sessions() if live is None else live).get(s["id"])
    if lv:
        ok, msg = type_into(lv, request_text(path))
        return ok, msg, path if ok else ""
    ok, msg = core.open_session(s, message=request_text(path))
    return ok, msg, path if ok else ""


def ready(path):
    """(complete?, what is still missing)"""
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        quiet = time.time() - os.stat(path).st_mtime
    except (OSError, ValueError):
        return False, "not written yet"
    if quiet < QUIET:
        return False, "just changed; waiting for it to settle"
    text = re.sub(r"(?ms)^(```|~~~).*?^\1[^\n]*$", "", text)       # headings inside code don't count
    lines = [l.strip() for l in text.strip().split("\n")]
    if not lines or lines[-1].strip("*`#. ") != END:
        return False, "still being written"
    heads = [l.lstrip("# ").strip("*: ").lower() for l in lines if l.startswith("#")]
    gone = [n for n in SECTIONS if not any(n.lower() in h for h in heads)]
    return (not gone), ("missing: " + ", ".join(gone) if gone else "")


def part_name(title):
    m = re.match(r"^(.*?) \(part (\d+)\)$", title)
    return f"{m[1]} (part {int(m[2]) + 1})" if m else f"{title[:100]} (part 2)"


def go_on(s, path, extra="", start_session=None):
    """Open the next part. Returns (ok, message)."""
    done, why = ready(path)
    if not done:
        return False, "the handover isn't complete: " + why
    if not os.path.exists(s["path"]):                # it was archived, and reopening moved it
        s = next((x for x in core.all_sessions() if x["id"] == s["id"]), None)
        if s is None:
            return False, "the earlier conversation's file couldn't be found"
    o = dict(settings_of(s["path"]), cwd=s.get("cwd") or core.HOME, remote=True,
             name=part_name(s["title"]))
    o["message"] = (f"You are continuing an earlier session. Read all of {path} first. The full "
                    f"earlier conversation is in {s['path']}: search it whenever a detail is "
                    "missing or unclear. Tell me in a few lines where things stand and what "
                    "comes next, then wait for my go-ahead." + (" " + extra if extra else ""))
    return (start_session or core.start_session)(o)
