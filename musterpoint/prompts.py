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


def _squash(t):
    return " ".join((t or "").split())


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
    at_bottom = len(after) <= 2 and (not after or "esc" in after[-1].lower())   # Claude's own footer only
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
    """The steps this session asked permission for in the last half hour, newest last:
    [{"id", "name", "input"}], as Claude handed them to Musterpoint's permission hook."""
    try:
        with open(os.path.join(PERMS, sid + ".json")) as fh:
            recs = json.load(fh)
    except (OSError, ValueError):
        return []
    out = []
    for r in recs if isinstance(recs, list) else []:
        if isinstance(r, dict) and isinstance(r.get("tool_input"), dict) and isinstance(r.get("at"), (int, float)) \
                and time.time() - r["at"] < 1800:
            out.append({"id": f"{r['at']:.6f}", "name": str(r.get("tool_name") or ""), "input": r["tool_input"]})
    return out


def _matches(p, step):
    """Does the question on the screen ask about this recorded step?"""
    inp = step["input"]
    if step["name"] == "Bash":
        return bool(p["detail"]) and _squash(p["detail"]) == _squash(str(inp.get("command", "")))
    where = inp.get("file_path") or inp.get("notebook_path") or inp.get("path") or inp.get("url") or ""
    if not isinstance(where, str) or not where:
        return False
    screen = " ".join([p["kind"], p["title"], p["detail"], p["question"]])
    return where in screen or os.path.basename(where) in screen


def shown(step):
    """The step's input as you are shown it: the whole command, or what it changes and where."""
    inp = step["input"]
    if step["name"] == "Bash":
        return str(inp.get("command", ""))
    keep = {k: v for k, v in inp.items() if isinstance(v, (str, int, float, bool))}
    return "\n".join(f"{k}: {v}" for k, v in keep.items())


def _ready(sid, lv):
    """(pane, "") when this very session is waiting for a permission prompt we may answer."""
    pane = core._pane(lv or {})
    if not pane:
        return "", "it runs in a plain terminal tab, so answer it in its window"
    now = core.live_sessions().get(sid)
    if not now or now.get("pid") != lv.get("pid") or core._pane(now) != pane:
        return "", "it isn't the same session any more"
    if now.get("status") != "waiting" or "permission" not in (now.get("waitingFor") or ""):
        return "", "it isn't waiting for a permission answer any more"
    if not core._owns(pane, lv["pid"]):
        return "", "its terminal belongs to something else"
    q = subprocess.run(["tmux", "display-message", "-p", "-t", pane, "#{pane_in_mode}"],
                       capture_output=True, text=True, timeout=5).stdout.strip()
    if q != "0":
        return "", "its window is scrolled up; scroll to the bottom first"
    return pane, ""


def read(sid, lv, path, wait=0.0):
    """What a waiting session asks: {"step", "text", "can_allow", "why_not", "seen", ...} or None.
    wait: seconds to give Claude to write the step down (it marks itself waiting a moment before)."""
    pane, _why = _ready(sid, lv)
    if not pane:
        return None
    p = parse(core._screen(pane))
    if not p:
        return None
    end = time.time() + wait
    while True:
        step = next((s for s in reversed(pending(sid)) if _matches(p, s)), None)
        if step or time.time() >= end:
            break
        time.sleep(0.4)
    why = ""
    if not p["at_bottom"]:
        why = "the question isn't at the bottom of its screen as Claude shows it"
    elif not step and not os.path.isdir(PERMS):
        why = "switch on Settings > Answer permission questions here first"
    elif not step:
        why = "the question on its screen doesn't match the step Claude handed over"
    elif _squash(p["choices"][0][1]).lower() != "yes":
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
        key = "1" if allow else "Escape"
        if subprocess.run(["tmux", "send-keys", "-t", pane, key], timeout=5).returncode:
            return False, "the key couldn't be pressed"
        end = time.time() + 6
        while time.time() < end:
            time.sleep(0.4)
            again = parse(core._screen(pane))
            if not again or f"{seen.split(':')[0]}:{again['sig']}" != seen:
                return True, "allowed, this once" if allow else "denied: it will ask what to do instead"
        return False, "the key was pressed, but the question is still there; look at its window"
