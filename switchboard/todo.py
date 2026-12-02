"""The Answers inbox's view of your to-do file (config "todo_file").

Reads every open "- [ ]" item with its section and any default it names, and writes
answers back. An answered item is ticked and marked "not checked yet", so a later
check can confirm it was really done, or reopen it. Writing changes only the one
line asked for, and refuses if that line has changed since it was read.
"""

import contextlib
import fcntl
import os
import re
import tempfile
import time

LOCKS = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                     "switchboard")
BOX = re.compile(r"^(\s*[-*]\s*\[)([ xX])(\]\s*)(.*)$")
DEFAULT = re.compile(r"\bdefault\b(?:\s+is)?\s*[:=]\s*([^)\n]+)", re.I)
UNCHECKED = "not checked yet"
MARK = f"; {UNCHECKED})"
KINDS = [("Decide", ("decide", "answer", "choose", "approve", "confirm", "tell", "your")),
         ("Type", ("type", "run", "install")),
         ("Play & try", ("play", "try", "test", "listen", "look", "watch", "open")),
         ("Read", ("read", "know", "learn")),
         ("Do", ())]


class Changed(Exception):
    """The file no longer holds the line we read; nothing was written."""


def kind_of(text):
    words = re.findall(r"[a-z]+", re.sub(r"\(.*?\)", "", text.lower()))
    first = words[0] if words else ""
    return next((k for k, w in KINDS if first in w), "Do")


def parse(text):
    """Every checkbox item, in file order."""
    items, sec, cur = [], "", None
    for n, line in enumerate(text.split("\n")):
        if line.startswith("#"):
            sec, cur = line.lstrip("#").strip(), None
            continue
        m = BOX.match(line)
        if m:
            cur = {"line": n, "raw": line, "done": m.group(2) != " ", "section": sec,
                   "body": [m.group(4).strip()]}
            items.append(cur)
        elif cur and line[:1] in (" ", "\t") and line.strip():
            cur["body"].append(line.strip())
        else:
            cur = None
    for it in items:
        it["text"] = " ".join(it.pop("body")).encode("utf-8", "replace").decode()
        plain = it["text"].replace("**", "").replace("`", "")
        it["kind"] = kind_of(plain)
        d = DEFAULT.search(plain)
        it["default"] = d.group(1).strip(" .?:") if d else ""
        it["unchecked"] = it["done"] and it["raw"].rstrip().endswith(MARK)
    return items


def load(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as fh:
            return parse(fh.read())
    except OSError:
        return []


@contextlib.contextmanager
def _locked(path):
    os.makedirs(LOCKS, exist_ok=True)
    with open(os.path.join(LOCKS, "todo.lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        yield


def _change(path, item, make):
    """Replace item's one line with make(match). Raises Changed if it isn't there."""
    real = os.path.realpath(path)                    # keep a symlinked file a symlink
    with _locked(real):
        st = os.stat(real)
        with open(real, encoding="utf-8", errors="surrogateescape", newline="") as fh:
            raw = fh.read()
        eol = "\r\n" if "\r\n" in raw else "\n"          # written back the way it was
        if raw.replace("\r\n", "").count("\n") and eol == "\r\n":
            raise Changed("the file mixes two kinds of line ending; nothing written")
        lines = raw.split(eol)
        same = [p["line"] for p in parse("\n".join(lines))
                if p["raw"] == item["raw"] and p["section"] == item["section"]]
        if item["line"] in same:
            n = item["line"]
        elif len(same) == 1:                         # moved, but still only one like it
            n = same[0]
        else:
            raise Changed("that item changed in the file since it was read")
        lines[n] = make(BOX.match(lines[n]))
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(real))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape",
                           newline="") as fh:
                fh.write(eol.join(lines))
            os.chmod(tmp, st.st_mode & 0o7777)
            if os.stat(real).st_mtime_ns != st.st_mtime_ns:
                raise Changed("the file was edited at the same moment; try again")
            os.replace(tmp, real)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
    return lines[n]


def _note(text):
    return re.sub(r"[()]", "", " ".join(str(text).split()))[:400]


def answer(path, item, text):
    """Tick an item with your answer; it stays "not checked yet" until checked."""
    day = time.strftime("%-d %b")
    return _change(path, item, lambda m: f"{m[1]}x{m[3]}{m[4].rstrip()} "
                   f"(answered {day}: {_note(text) or 'done'}"
                   + (")" if item["kind"] == "Decide" else MARK))   # a decision needs no proof


def _mark(line, word):
    line = line.rstrip()
    return line[:-len(MARK)] + f"; {word})" if line.endswith(MARK) else line


def checked(path, item, proof=""):
    day = time.strftime("%-d %b")
    return _change(path, item, lambda m: _mark(m[0], f"checked {day}"
                                               + (f": {_note(proof)}" if proof else "")))


def my_word(path, item):
    return _change(path, item, lambda m: _mark(m[0], "marked done by you"))


def reopen(path, item, why=""):
    day = time.strftime("%-d %b")

    def make(m):
        body = m[4].rstrip()                         # your answer is kept, just not the mark
        body = body[:-len(MARK)] + ")" if body.endswith(MARK) else body
        return f"{m[1]} {m[3]}{body} (reopened {day}{': ' + _note(why) if why else ''})"
    return _change(path, item, make)
