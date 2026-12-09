"""Which sessions grew out of which: part 2s, forks, and links you confirm yourself.

Links Musterpoint makes are recorded as they happen. For older sessions it only
suggests, from what is in the files, and you say yes or no.
"""

import json
import os
import re
import time

from . import core

SCAN = os.path.join(core.STATE, "family-scan.json")
WORD = re.compile(r"HANDOVER|HANDOFF|TAKEOVER|PRIMER|NEXT-SESSION", re.I)
# Bounded both ways, and only tried where WORD is present: long unbroken lines stay quick.
NAME = re.compile(r"(?<![\w./~+-])[\w./~+-]{0,220}?(?:HANDOVER|HANDOFF|TAKEOVER|PRIMER|NEXT-SESSION)"
                  r"[\w.+-]{0,120}?\.md(?![\w])", re.I)
LINE = 400_000                    # longer lines are pasted files or pictures, not handovers
GENERIC = {"handover.md", "handoff.md", "primer.md", "next-session.md", "takeover.md"}
HOW = {"handover": "Part 2 of", "fork": "Copy of", "you": "A later part of"}


def _data(st=None):
    d = (st or core.load_state()).get("family") or {}
    d = d if isinstance(d, dict) else {}
    links = d.get("links") if isinstance(d.get("links"), dict) else {}
    links = {k: v for k, v in links.items() if isinstance(v, dict) and isinstance(v.get("parent"), str)}
    no = d.get("no") if isinstance(d.get("no"), list) else []
    expect = [e for e in d.get("expect") or [] if isinstance(e, dict) and isinstance(e.get("when"), (int, float))]
    return dict(d, links=links, no=no, expect=expect)


def parent(sid, st=None):
    return (_data(st)["links"].get(sid) or {}).get("parent", "")


def children(sid, st=None):
    return [c for c, v in _data(st)["links"].items() if v.get("parent") == sid]


def ancestors(sid, st=None):
    """Parents, nearest first (safe even if the record were to loop)."""
    links, out = _data(st)["links"], []
    while True:
        sid = (links.get(sid) or {}).get("parent")
        if not sid or sid in out:
            return out
        out.append(sid)


def tree(sid, st=None):
    """[(depth, id)] for sid's whole family, oldest first."""
    up = ancestors(sid, st)
    links = _data(st)["links"]
    kids = {}
    for c, v in links.items():
        kids.setdefault(v.get("parent"), []).append((v.get("when", 0), c))
    out, todo, seen = [], [(0, up[-1] if up else sid)], set()
    while todo:
        d, x = todo.pop()
        if x in seen:
            continue
        seen.add(x)
        out.append((d, x))
        todo += [(d + 1, c) for _w, c in sorted(kids.get(x, []), reverse=True)]
    return out


def link(child, par, how="you"):
    """Record it. Returns a problem or ""."""
    bad = []

    def put(st):
        d = _data(st)
        if child == par:
            bad.append("a session can't continue itself")
        elif child in ancestors(par, st):
            bad.append("that would make a loop: the other one already continues this one")
        else:
            d["links"][child] = {"parent": par, "how": how, "when": time.time()}
            st["family"] = d
    core.update_state(put)
    return bad[0] if bad else ""


def unlink(child):
    def put(st):
        d = _data(st)
        d["links"].pop(child, None)
        st["family"] = d
    core.update_state(put)


def refuse(child, par):
    def put(st):
        d = _data(st)
        if f"{child}|{par}" not in d["no"]:
            d["no"].append(f"{child}|{par}")
        st["family"] = d
    core.update_state(put)


def expect(par, how, sessions, key=""):
    """Something was just started from par: recognise it when it appears."""
    def put(st):
        d = _data(st)
        d["expect"] = [e for e in d["expect"] if time.time() - e["when"] < 2 * 86400][-20:]
        d["expect"].append({"parent": par, "how": how, "key": key, "when": time.time(),
                            "known": [s["id"] for s in sessions]})
        st["family"] = d
    core.update_state(put)


def _first_texts(path, n=1):
    out = []
    try:
        with open(path, "rb") as fh:
            for e in core._lines(fh, 0, 2 * 1024 * 1024):
                t = core._prompt_text(e)
                if t:
                    out.append(t)
                    if len(out) >= n:
                        break
    except OSError:
        pass
    return out


def _replies(path):
    """The ids of Claude's first replies: a fork copies them, a new session never has them."""
    out = set()
    try:
        with open(path, "rb") as fh:
            for e in core._lines(fh, 0, 2 * 1024 * 1024):
                m = e.get("message")
                if e.get("type") == "assistant" and isinstance(m, dict) and m.get("id"):
                    out.add(str(m["id"]))
                    if len(out) >= 20:
                        break
    except OSError:
        pass
    return out


def match(sessions):
    """Link sessions that have appeared since expect(). Returns [(child, parent)]."""
    ex = [e for e in _data()["expect"] if time.time() - e["when"] < 2 * 86400]
    if not ex:
        return []
    by, done, made = {s["id"]: s for s in sessions}, [], []
    for e in ex:
        for s in sessions:
            if s["id"] in e["known"] or s.get("agent", "claude") != "claude" or parent(s["id"]):
                continue
            if e["how"] == "handover":
                hit = any(e["key"] in t for t in _first_texts(s["path"]))
            else:                                    # a fork begins with the same replies
                p = by.get(e["parent"])
                hit = bool(p) and s.get("first_prompt") and s["first_prompt"] == p.get("first_prompt") \
                    and s.get("cwd") == p.get("cwd") and bool(_replies(s["path"]) & _replies(p["path"]))
            if hit:
                if not link(s["id"], e["parent"], e["how"]):
                    made.append((s["id"], e["parent"]))
                done.append(e)
                break
    if done:
        def put(st):
            d = _data(st)
            d["expect"] = [e for e in d["expect"] if e not in done]
            st["family"] = d
        core.update_state(put)
    return made


# ---- suggestions for older sessions ------------------------------------------------------

def _scan_one(path):
    """When it began and ended, handover files its first words name, and ones it wrote."""
    out = {"start": "", "end": "", "first": [], "wrote": []}
    n = 0
    with open(path, "rb") as fh:
        for raw in fh:
            if len(raw) > LINE:
                continue
            early = n < 3 and b'"user"' in raw
            if not early and not (b'"tool_use"' in raw and WORD.search(raw.decode("utf-8", "replace"))):
                if not out["start"]:
                    m = re.search(rb'"timestamp":\s*"([^"]{19,30})"', raw)
                    out["start"] = m[1].decode() if m else ""
                continue
            l = raw.decode("utf-8", "replace")
            if not out["start"]:
                m = re.search(r'"timestamp":\s*"([^"]{19,30})"', l)
                out["start"] = m[1] if m else ""
            try:
                d = json.loads(l)
            except ValueError:
                continue
            if d.get("type") == "user" and n < 3:
                t = core._prompt_text(d)
                if t:
                    n += 1
                    out["first"] += NAME.findall(t[:20_000])[:5]
            elif d.get("type") == "assistant":
                for b in (d.get("message") or {}).get("content") or []:
                    if not isinstance(b, dict) or b.get("type") != "tool_use":
                        continue
                    i = b.get("input") or {}
                    if b.get("name") == "Write":
                        m = NAME.search(str(i.get("file_path") or ""))
                        if m:
                            out["wrote"].append(m[0])
                    elif b.get("name") == "Bash":
                        c = str(i.get("command") or "")
                        if not WORD.search(c):
                            continue
                        out["wrote"] += [m[1] for m in re.finditer(
                            r"(?:>\s{0,4}|tee\s{1,4}|open\(\s{0,4}[\"'])(" + NAME.pattern + ")", c[:60_000], re.I)]
    out["first"], out["wrote"] = sorted(set(out["first"])), sorted(set(out["wrote"]))[:60]
    return out


def look(sessions):
    """suggest(), remembered for waiting(). Returns the suggestions."""
    found = suggest(sessions)

    def put(st):
        st.setdefault("family", {})["found"] = [list(x) for x in found][:200]
        st["family"]["looked"] = time.time()
    core.update_state(put)
    return found


def looked(st=None):
    """When the last look was, or 0."""
    return ((st or core.load_state()).get("family") or {}).get("looked") or 0


def waiting(sessions, st=None):
    """Remembered suggestions you haven't answered yet."""
    st = st or core.load_state()
    d, ids = _data(st), {s["id"] for s in sessions}
    return [tuple(x) for x in (st.get("family") or {}).get("found") or []
            if len(x) == 3 and x[0] in ids and x[1] in ids and x[0] not in d["links"]
            and f"{x[0]}|{x[1]}" not in d["no"] and x[0] not in ancestors(x[1], st)]


def suggest(sessions, progress=None):
    """[(child, parent, why)] not yet answered, surest first. Reads every conversation the
    first time; afterwards only those that changed."""
    try:
        with open(SCAN) as fh:
            cache = json.load(fh)
    except (OSError, ValueError):
        cache = {}
    mine = [s for s in sessions if s.get("agent", "claude") == "claude" and not core.is_small(s)]
    info, read = {}, 0
    core._private_dir(core.STATE)
    for n, s in enumerate(mine):
        c = cache.get(s["id"])
        if not c or c.get("size") != s["size"]:
            try:
                c = dict(_scan_one(s["path"]), size=s["size"], end=time.strftime(
                    "%Y-%m-%dT%H:%M:%S", time.gmtime(s["mtime"])))
            except Exception:                        # one odd file must not stop the others
                continue
            read += 1
            if read % 50 == 0:                       # stopped half-way: not all again
                core.atomic_write(SCAN, json.dumps(dict(cache, **info)), 0o600)
        info[s["id"]] = c
        if progress:
            progress(n + 1, len(mine))
    core.atomic_write(SCAN, json.dumps(info), 0o600)
    st = core.load_state()                           # once: there are many pairs
    d = _data(st)
    real = lambda p: os.path.realpath(os.path.expanduser(p)) if p.startswith(("/", "~")) else ""
    wrote_by, names_by = {}, {}
    for o in mine:
        b = info.get(o["id"])
        if b:
            wrote_by[o["id"]] = {real(p) for p in b["wrote"]} - {""}
            names_by[o["id"]] = {os.path.basename(p).lower() for p in b["wrote"]} - GENERIC
    up_of = {o["id"]: set(ancestors(o["id"], st)) for o in mine if o["id"] in d["links"]}
    out = []
    for s in mine:
        a = info.get(s["id"])
        if not a or s["id"] in d["links"]:
            continue
        best = None
        for o in mine:
            b = info.get(o["id"])
            if not b or o["id"] == s["id"] or not a["start"] or b["start"] >= a["start"] \
                    or f"{s['id']}|{o['id']}" in d["no"] or s["id"] in up_of.get(o["id"], ()):
                continue
            wrote, names = wrote_by[o["id"]], names_by[o["id"]]
            for f in a["first"]:
                if real(f) and real(f) in wrote:
                    score, why = 3, f"Its first message names {os.path.basename(f)}, which the older one wrote"
                elif os.path.basename(f).lower() in names:
                    score, why = 2, f"Its first message names a file called {os.path.basename(f)}, like one the older one wrote"
                else:
                    continue
                if not best or (score, b["end"]) > best[0]:
                    best = ((score, b["end"]), o["id"], why)
            if o.get("cwd") == s.get("cwd") and len(s["title"]) > 12 and \
                    s["title"].lower()[:40] == o["title"].lower()[:40]:
                if not best or (1, b["end"]) > best[0]:
                    best = ((1, b["end"]), o["id"], "Same name and folder, and it started later")
        if best:
            out.append((best[0][0], s["id"], best[1], best[2]))
    return [(c, p, w) for _n, c, p, w in sorted(out, reverse=True)]
