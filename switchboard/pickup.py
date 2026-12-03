"""Pick up what a session's last message tells you to do next.

Three things are recognised, and nothing starts without your Yes:
  read   "Read /some/handover.md ..."   -> a new session, given exactly that line
  claude "claude --model opus '...'"    -> a new session with those settings
  type   any other one-line command     -> a terminal with the line typed in, NOT run:
                                           you press Enter there, or close it
"""

import json
import os
import re
import shlex
import shutil
import unicodedata

from . import core

TAIL = 4 * 1024 * 1024
FENCE = re.compile(r"(?ms)^ {0,3}(`{3,}|~{3,})([\w+-]*)[^\n]*\n(.*?)^ {0,3}\1[`~]*[ \t]*$")
SHELLS = ("", "bash", "sh", "shell", "console", "zsh")
READ = re.compile(r"\bRead (?:all of )?[`\"“]?((?:/|~/)[^`\"”\n]*?\.(?:md|txt))(?![\w/])")
FLAGS = {"--model": "model", "--effort": "effort", "--permission-mode": "permission",
         "--name": "name", "-n": "name"}
META = set(";|&<>$`\\\n(){}*?!#")       # anything the shell would act on
LONGEST = 3000                  # letters: anything longer isn't offered, rather than cut short
PERMITTED = ("manual", "plan", "acceptEdits", "auto", "dontAsk")     # never: skip every check
SKIPS = re.compile(r"dangerously|bypassPermissions|skip-permissions", re.I)


def last_message(path):
    """Claude's last message in a conversation: all its text since you last spoke."""
    out = []
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            for e in core._lines(fh, max(0, size - TAIL), TAIL):
                if e.get("isSidechain"):
                    continue
                if core._prompt_text(e):
                    out = []
                elif e.get("type") == "assistant" and isinstance(e.get("message"), dict):
                    c = e["message"].get("content")
                    out += [x["text"] for x in (c if isinstance(c, list) else [])
                            if isinstance(x, dict) and x.get("type") == "text"
                            and isinstance(x.get("text"), str) and x["text"].strip()]
    except OSError:
        return ""
    return "\n\n".join(out[-3:])


def _plain(line):
    """One line, exactly as it will be shown and used: no invisible letters, and one space
    where there were several, so nothing can hide."""
    out = []
    for c in line:
        if c.isspace():
            out.append(" ")
        elif unicodedata.category(c)[0] != "C" and c not in "\u034f\u115f\u1160\u2800\u3164\uffa0" \
                and not "\ufe00" <= c <= "\ufe0f" and not "\U000e0100" <= c <= "\U000e01ef":
            out.append(c)
    return " ".join("".join(out).split())


def _mixes_direction(text):
    """Right-to-left letters can make a command read in another order than it runs."""
    return any(unicodedata.bidirectional(c) in ("R", "AL", "AN") for c in text)


def _claude(line, cwd):
    """Options for a new session from one `claude ...` command, or None if any part of it
    isn't something Switchboard can start itself."""
    o = {"cwd": cwd, "remote": core.remote_default()}
    m = re.match(r"^cd\s+(\"[^\"$`\\]+\"|'[^']+'|[^\s;&|\"'$`\\]+)\s*&&\s*(.*)$", line)
    if m:
        d = os.path.expanduser(m[1].strip("\"'"))
        o["cwd"] = d if os.path.isabs(d) else os.path.join(cwd, d)
        line = m[2]
    try:
        words = shlex.split(line)
    except ValueError:
        return None
    if not words or words[0] != "claude" or SKIPS.search(line):
        return None
    # outside quotes, the shell must have nothing to do; inside double quotes, nothing to expand
    bare = re.sub(r"'[^']*'", "", line)
    if META & set(re.sub(r"\"[^\"]*\"", "", bare)) or re.search(r"[$`\\]", bare):
        return None
    words = words[1:]
    if any(SKIPS.search(w) for w in words):           # also after quotes are taken away
        return None
    while words:
        w = words.pop(0)
        name, eq, val = w.partition("=")
        if name in FLAGS:
            if not eq:
                if not words:
                    return None
                val = words.pop(0)
            if not val.strip() or val.lstrip().startswith("-"):
                return None                           # it could be read as another option
            o[FLAGS[name]] = val
        elif w == "--":
            if len(words) != 1:
                return None
            o["message"] = words.pop(0)
        elif w.startswith("-") or "message" in o:
            return None
        else:
            o["message"] = w
    if o.get("effort", "low") not in core.EFFORTS or \
            o.get("permission", "manual") not in PERMITTED:
        return None
    return o


def _runs(line, cwd):
    """Does it begin with a program that is really here? (Prose and /slash commands don't.)"""
    if "…" in line or "<" in line.split("<<")[0] and re.search(r"<[a-z][\w -]*>", line):
        return False                                  # a pattern to fill in, not a command
    m = re.match(r"^cd\s+(\"[^\"]+\"|'[^']+'|[^\s;&|]+)\s*&&\s*(.+)$", line)
    if m:
        cwd, line = os.path.join(cwd, os.path.expanduser(m[1].strip("\"'"))), m[2]
    m = re.match(r"^(?:[A-Za-z_]\w*=\S*\s+)*([\w./~+-]+)(?:\s|$)", line)
    if not m:
        return False
    w = os.path.expanduser(m[1])
    return os.path.isfile(os.path.join(cwd, w)) if "/" in w else bool(shutil.which(w))


def steps(s, text=None):
    """[{"kind", "show", ...}] for session s, most useful first. "show" is exactly what
    would be sent or typed."""
    text = last_message(s["path"]) if text is None else text
    cwd = s.get("cwd") or core.HOME
    out, seen = [], set()

    def add(step):
        if step["show"] not in seen and len(out) < 6 and len(step["show"]) <= LONGEST and not (
                step["kind"] == "type" and _mixes_direction(step["show"])):
            seen.add(step["show"])
            out.append(step)
    # what it wrote in code blocks, then short pieces of `code`, then plain lines
    lines = []
    for _ticks, lang, body in FENCE.findall(text):
        body = body.replace("\\\n", " ")
        ls = [l for l in (_plain(re.sub(r"^\s*[$❯]\s+", "", l)) for l in body.split("\n"))
              if l and not l.startswith("#")]
        if lang.lower() in SHELLS + ("text", "md", "markdown"):
            lines += [(l, lang.lower() in SHELLS and len(ls) <= 6) for l in ls]
    rest = FENCE.sub("", text)
    lines += [(_plain(c), False) for c in re.findall(r"`([^`\n]{4,2000})`", rest)]
    lines += [(_plain(l), False) for l in rest.split("\n")]
    for line, block in lines:
        m = READ.search(line)
        if m and not re.match(r"^(cd\s|claude\s)", line):
            f = os.path.expanduser(m[1])
            if os.path.isfile(f):
                msg = re.sub(r"^(?:[-*>]|\d+[.)])\s+", "", line).strip("`*>\"“” ")
                add({"kind": "read", "file": f, "show": msg, "cwd": cwd})
                continue
        if re.match(r"^(cd\s.*&&\s*)?claude(\s|$)", line):
            o = _claude(line, cwd)
            if o:
                add({"kind": "claude", "show": line, "opts": o})
                continue
            if not block and not re.match(r"^(cd\s.*&&\s*)?claude\s+[-\"']", line):
                continue                              # "claude is ..." in a sentence
            add({"kind": "type", "show": line, "cwd": cwd})
        elif block and _runs(line, cwd):
            add({"kind": "type", "show": line, "cwd": cwd})
    order = {"read": 0, "claude": 1, "type": 2}
    return sorted(out, key=lambda x: order[x["kind"]])


def skips_checks(step):
    """Might it turn off Claude's permission checks? (Quotes can split a word in two.)"""
    return bool(SKIPS.search(step["show"]) or SKIPS.search(re.sub(r"[\"'\\]", "", step["show"])))


def options(s, step):
    """The new session a "read" or "claude" step would start."""
    from . import handover
    if step["kind"] == "claude":
        o = dict(step["opts"])
        if o.get("permission") not in (None, "") + PERMITTED:
            o["permission"] = ""
    else:
        o = dict(handover.settings_of(s["path"]), cwd=step["cwd"], remote=core.remote_default(), message=step["show"])
    o.setdefault("name", handover.part_name(s["title"]))
    return o


# The command is typed as if by you: nothing runs until Enter is pressed in that window.
ASK = ('printf "%s\\n\\n" "Switchboard typed this for you. Nothing has run yet: press Enter to run it, '
       'or Ctrl+C to cancel."; trap "exec bash" INT; read -r -e -i "$1" c && trap - INT && eval "$c"; exec bash')


def command(o):
    """The whole command a new session would be started with, as you would type it."""
    argv, problem = core.build_command(dict(o))
    return ("", problem) if problem else (shlex.join(["claude"] + argv[1:]), "")


def do(s, step, start_session=None, launch=None, opts=None):
    """Carry out a step you have said Yes to (opts: the settings you were shown).
    Returns (ok, message)."""
    if step["kind"] == "type":
        cwd = step["cwd"]
        if not os.path.isdir(cwd):
            return False, f"folder not found: {cwd} (is that drive plugged in?)"
        cmd = shlex.join(["bash", "-c", ASK, "bash", step["show"]])
        ok, msg = (launch or core._launch)(cmd, "Press Enter to run: " + s["title"][:24], cwd, "type-" + s["id"][:8])
        return ok, msg + ": the command is typed there, not run" if ok else msg
    return (start_session or core.start_session)(opts or options(s, step))
