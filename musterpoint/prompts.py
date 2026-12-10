"""Answer a Claude Code permission question ("Do you want to proceed?") from Musterpoint.

read(lv) reads the question from the session's own screen (only sessions running in tmux):
what kind of step it is ("Bash command", "Edit file"…), its description, the details (the command,
the change) and the choices. answer(lv, allow, seen) presses one key in that session:

  allow  "1" (the first choice, always "Yes": this one time only)
  deny   Esc (Claude stops that step and asks what to do instead)

It answers only when Claude says the session is waiting for a permission prompt, the screen still
shows the very question you were shown (same text), its first choice is "Yes", and nothing else is
being typed into it. Choices that change settings ("always allow", "auto mode") are left to the
session's own window.
"""

import hashlib
import re
import subprocess
import time

from . import core

QUESTION = re.compile(r"^\s*Do you want to .*\?\s*$")
CHOICE = re.compile(r"^\s*(?:❯\s*)?(\d)\.\s+(.*\S)\s*$")
RULE = re.compile(r"^\s*[─━]{8,}\s*$")
DASH = re.compile(r"^\s*[╌┄-]{8,}\s*$")


def parse(screen):
    """The permission question on a Claude screen, or None:
    {"kind", "title", "detail", "question", "choices": [(n, text)], "sig"}."""
    lines = [l.rstrip() for l in screen.splitlines()]
    q = max((i for i, l in enumerate(lines) if QUESTION.match(l)), default=None)
    if q is None:
        return None
    choices = []
    for l in lines[q + 1:q + 8]:
        m = CHOICE.match(l)
        if m:
            choices.append((int(m[1]), m[2]))
        elif choices and l.strip():
            break
    if not choices or choices[0][0] != 1:
        return None
    top = max((i for i in range(q) if RULE.match(lines[i])), default=None)
    block = lines[top + 1:q] if top is not None else lines[max(0, q - 30):q]
    block = [l for l in block]
    kind = next((l.strip() for l in block if l.strip()), "")
    rest = block[block.index(next(l for l in block if l.strip())) + 1:] if kind else []
    title, detail, inside = [], [], False
    for l in rest:
        if DASH.match(l):
            inside = not inside
            continue
        (detail if inside else title).append(l.strip())
    title = " ".join(x for x in title if x)
    detail = "\n".join(detail).strip("\n")
    question = lines[q].strip()
    sig = hashlib.sha256("\n".join([kind, title, detail, question] + [c[1] for c in choices]).encode()).hexdigest()[:16]
    return {"kind": kind[:80], "title": title[:400], "detail": detail[:4000], "question": question,
            "choices": choices, "sig": sig}


def _ready(lv):
    """(pane, "") when this session is waiting for a permission prompt we may answer, else ("", why)."""
    pane = core._pane(lv or {})
    if not pane:
        return "", "it runs in a plain terminal tab, so answer it in its window"
    now = next((v for v in core.live_sessions().values() if v.get("pid") == lv.get("pid")), None)
    if not now or now.get("status") != "waiting" or "permission" not in (now.get("waitingFor") or ""):
        return "", "it isn't waiting for a permission answer any more"
    if not core._owns(pane, lv["pid"]):
        return "", "its terminal belongs to something else"
    q = subprocess.run(["tmux", "display-message", "-p", "-t", pane, "#{pane_in_mode}"],
                       capture_output=True, text=True, timeout=5).stdout.strip()
    if q != "0":
        return "", "its window is scrolled up; scroll to the bottom first"
    return pane, ""


def read(lv):
    """The question a waiting session is asking, or None."""
    pane, why = _ready(lv)
    return parse(core._screen(pane)) if pane else None


def answer(lv, allow, seen):
    """Allow (once) or deny the question you saw (seen: its "sig"). Returns (ok, message)."""
    pane = core._pane(lv or {})
    with core.pane_lock(pane or "none") as mine:
        if not mine:
            return False, "something else is being typed into it; try again in a moment"
        pane, why = _ready(lv)
        if not pane:
            return False, why
        p = parse(core._screen(pane))
        if not p:
            return False, "the question isn't on its screen any more"
        if p["sig"] != seen:
            return False, "it is asking something different now: look again before answering"
        if not p["choices"][0][1].lower().startswith("yes"):
            return False, "its first choice isn't a plain Yes, so answer it in its window"
        key = "1" if allow else "Escape"
        if subprocess.run(["tmux", "send-keys", "-t", pane, key], timeout=5).returncode:
            return False, "the key couldn't be pressed"
        end = time.time() + 6
        while time.time() < end:
            time.sleep(0.4)
            again = parse(core._screen(pane))
            if not again or again["sig"] != seen:
                return True, "allowed, this once" if allow else "denied: it will ask what to do instead"
        return False, "the key was pressed, but the question is still there; look at its window"
