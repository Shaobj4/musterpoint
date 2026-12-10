"""Answer a Claude Code permission question ("Do you want to proceed?") from Musterpoint.

What you are shown comes from Claude itself: just before it asks, it hands the step it wants to run
(its tool and full input) to Musterpoint's permission hook, which notes it for that session. The screen of the session
(tmux only) must show that same step, as Claude's question at the very bottom, before Allow is
offered. So text printed onto the screen can never stand in for the real question, and a long
command is shown whole, from the record, not from what fits on the screen.

  allow  presses "1", only when choice 1 is exactly "Yes" (this once); never a choice that changes
         settings ("always allow", "auto mode"): those stay in the session's own window
  deny   presses Esc (Claude stops that step and asks what to do instead)

An answer is pressed only when Claude says this very session (same id, same process, same terminal)
is waiting for a permission prompt, and the step and the screen are still exactly the ones you saw.
"""

import hashlib
import json
import os
import re
import subprocess
import time

from . import core

QUESTION = re.compile(r"^\s*Do you want to .*\?\s*$")
CHOICE = re.compile(r"^\s*(?:❯\s*)?(\d)\.\s+(.*\S)\s*$")
RULE = re.compile(r"^\s*[─━]{8,}\s*$")
DASH = re.compile(r"^\s*[╌┄-]{8,}\s*$")
SHOW = 20000                       # letters of a step's input shown; a longer one can't be allowed here


def parse(screen):
    """The permission question on a Claude screen, or None:
    {"kind", "title", "detail", "question", "choices": [(n, text)], "at_bottom", "sig"}."""
    lines = [l.rstrip() for l in screen.splitlines()]
    q = max((i for i, l in enumerate(lines) if QUESTION.match(l)), default=None)
    if q is None:
        return None
    choices, last = [], q
    for i in range(q + 1, min(len(lines), q + 9)):
        m = CHOICE.match(lines[i])
        if m:
            choices.append((int(m[1]), m[2]))
            last = i
        elif choices and lines[i].strip():
            break
    if not choices or choices[0][0] != 1:
        return None
    after = [l.strip() for l in lines[last + 1:] if l.strip()]
    at_bottom = len(after) == 1 and "esc to cancel" in after[0]       # Claude's own footer, and nothing else
    top = max((i for i in range(q) if RULE.match(lines[i])), default=None)
    block = [l.strip() for l in (lines[top + 1:q] if top is not None else lines[max(0, q - 30):q])]
    while block and not block[0]:
        block.pop(0)
    kind = block.pop(0) if block else ""
    title, detail, inside = [], [], False
    for l in block:
        if DASH.match(l):
            inside = not inside
            continue
        (detail if inside else title).append(l)
    title = " ".join(x for x in title if x)
    detail = "\n".join(detail).strip("\n")
    question = lines[q].strip()
    sig = hashlib.sha256("\n".join([kind, title, detail, question] + [c[1] for c in choices]).encode()).hexdigest()[:16]
    return {"kind": kind[:80], "title": title[:400], "detail": detail, "question": question,
            "choices": choices, "at_bottom": at_bottom, "sig": sig}


PERMS = os.path.join(core.STATE, "permissions")    # written by Musterpoint's permission hook


def pending(sid):
    """The steps this session asked permission for, as Claude handed them to Musterpoint's hook:
    [{"id", "at", "name", "input"}], oldest first."""
    try:
        with open(os.path.join(PERMS, sid + ".json")) as fh:
            recs = json.load(fh)
    except (OSError, ValueError):
        return []
    out = []
    for r in recs if isinstance(recs, list) else []:
        if isinstance(r, dict) and isinstance(r.get("tool_input"), dict) and isinstance(r.get("at"), (int, float)):
            out.append({"id": f"{r['at']:.6f}", "at": r["at"], "name": str(r.get("tool_name") or ""),
                        "input": r["tool_input"]})
    return out


def fresh(sid, since):
    """The one step handed over for this waiting moment (Claude calls the hook just before it marks
    itself waiting), or None when there is none or more than one."""
    near = [r for r in pending(sid) if since - 15 <= r["at"] <= since + 3]
    if len(near) != 1 or near[0]["name"] == "(too big)":
        return None                                   # none, several, or one too big to show
    return near[0]


LOCK = os.path.join(core.STATE, "permissions.lock")   # shared with the hook, outside its folder


def forget(sid, step_id):
    """Drop a step once it has been answered, so it can never stand in for a later one."""
    import fcntl
    path = os.path.join(PERMS, sid + ".json")
    try:
        with open(LOCK, "a") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            with open(path) as fh:
                recs = json.load(fh)
            keep = [r for r in recs if not (isinstance(r, dict) and f"{r.get('at', 0):.6f}" == step_id)]
            core.atomic_write(path, json.dumps(keep))
    except (OSError, ValueError, TypeError):
        pass


def _matches(p, step):
    """Is the question on the screen this step's shell command, word for word? (Only shell commands
    can be checked that exactly; other steps can be denied here, and answered in their window.)"""
    if step["name"] != "Bash" or p["kind"] != "Bash command":
        return False
    cmd = step["input"].get("command")
    if not isinstance(cmd, str) or not cmd or cmd != cmd.strip() or re.search(r"\s{2,}|[^\S ]|\\$", cmd):
        return False                     # one line, single spaces only: exactly what the screen can show
    return p["detail"] == cmd                         # character for character, on one line


def shown(step):
    """The step as you are shown it: a shell command whole; anything else as all of its input."""
    inp = step["input"]
    if step["name"] == "Bash" and isinstance(inp.get("command"), str):
        return inp["command"]
    return f"{step['name']}\n" + json.dumps(inp, indent=2, ensure_ascii=False)


def _ready(sid, lv):
    """(pane, "") when this very session is waiting for a permission prompt we may answer."""
    pane = core._pane(lv or {})
    if not pane:
        return "", "it runs in a plain terminal tab, so answer it in its window"
    now = core.live_sessions().get(sid)
    if not now or now.get("pid") != lv.get("pid") or core._pane(now) != pane:
        return "", "it isn't the same session any more"
    if _open_twice(sid):
        return "", "this conversation is open in two places, so answer it in its window"
    if now.get("status") != "waiting" or "permission" not in (now.get("waitingFor") or ""):
        return "", "it isn't waiting for a permission answer any more"
    if not core._owns(pane, lv["pid"]):
        return "", "its terminal belongs to something else"
    q = subprocess.run(["tmux", "display-message", "-p", "-t", pane, "#{pane_in_mode}"],
                       capture_output=True, text=True, timeout=5).stdout.strip()
    if q != "0":
        return "", "its window is scrolled up; scroll to the bottom first"
    return pane, ""


def _open_twice(sid):
    n = 0
    for f in os.listdir(core.LIVE_DIR) if os.path.isdir(core.LIVE_DIR) else []:
        try:
            with open(os.path.join(core.LIVE_DIR, f)) as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get("sessionId") == sid and isinstance(d.get("pid"), int) \
                and os.path.exists(f"/proc/{d['pid']}"):
            n += 1
    return n > 1


def read(sid, lv, path, wait=0.0):
    """What a waiting session asks: {"step", "text", "can_allow", "why_not", "seen", ...} or None.
    wait: seconds to give Claude to write the step down (it marks itself waiting a moment before)."""
    pane, _why = _ready(sid, lv)
    if not pane:
        return None
    p = parse(core._screen(pane))
    if not p:
        return None
    since = (core.live_sessions().get(sid) or lv).get("since") or 0
    since = since / 1000 if since > 1e11 else since
    end = time.time() + wait
    while True:
        step = fresh(sid, since) if since else None
        if step or time.time() >= end:
            break
        time.sleep(0.4)
    matched = bool(step) and _matches(p, step)
    why = ""
    if not p["at_bottom"]:
        why = "the question isn't at the bottom of its screen as Claude shows it"
    elif not step and not os.path.exists(os.path.join(core.STATE, "permissions.on")):
        why = "switch on Settings > Answer permission questions here first"
    elif not step:
        why = "Claude didn't hand over exactly one step for this question"
    elif step["name"] != "Bash":
        why = "only shell commands can be checked exactly enough to allow here"
    elif not matched:
        why = "the command on its screen isn't word for word the one Claude handed over"
    elif p["choices"][0][1] != "Yes":
        why = f"its first choice is “{p['choices'][0][1]}”, not a plain Yes"
    elif len(shown(step)) > SHOW:
        why = "the step is too long to show here in full"
    return {"kind": p["kind"], "title": p["title"], "question": p["question"], "choices": p["choices"],
            "step": step, "text": shown(step) if step else p["detail"], "can_allow": not why, "why_not": why,
            "seen": f"{step['id'] if step else '-'}:{p['sig']}"}


def answer(sid, lv, path, allow, seen):
    """Allow (once) or deny the question you saw. Returns (ok, message)."""
    pane = core._pane(lv or {})
    with core.pane_lock(pane or "none") as mine:
        if not mine:
            return False, "something else is being typed into it; try again in a moment"
        r = read(sid, lv, path, wait=2)
        if not r:
            return False, "the question isn't on its screen any more"
        if r["seen"] != seen:
            return False, "it is asking something different now: look again before answering"
        if allow and not r["can_allow"]:
            return False, r["why_not"] + ", so answer it in its window"
        pane, why = _ready(sid, lv)
        if not pane:
            return False, why
        last = read(sid, lv, path)                      # every check once more: the last thing before the key
        if not last or last["seen"] != seen or last["text"] != r["text"] or (allow and not last["can_allow"]):
            return False, "it is asking something different now: look again before answering"
        key = "1" if allow else "Escape"
        if subprocess.run(["tmux", "send-keys", "-t", pane, key], timeout=5).returncode:
            return False, "the key couldn't be pressed"
        end = time.time() + 6
        while time.time() < end:
            time.sleep(0.4)
            again = parse(core._screen(pane))
            if not again or f"{seen.split(':')[0]}:{again['sig']}" != seen:
                if r["step"]:
                    forget(sid, r["step"]["id"])        # answered: it can never stand in for a later one
                return True, "allowed, this once" if allow else "denied: it will ask what to do instead"
        return False, "the key was pressed, but the question is still there; look at its window"
