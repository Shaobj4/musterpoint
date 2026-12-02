"""Answers and "I did it" claims, sent to the session that asked.

An answer is delivered to the session. A claim asks the session to look for proof
rather than take your word, and to write its verdict to a small file:
  confirmed (with the proof) · not_done (the item comes back) · cannot_check
Nothing is hidden for good until it is delivered, confirmed or you mark it
"my word only". Claims wait in a queue until their session is open and free.
"""

import json
import os
import re
import time
import uuid

from . import core

DIR = os.path.join(core.HOME, ".local", "share", "switchboard", "claims")
BATCH = 5                        # at most this many items in one message
VERDICTS = {"answer": ("received",), "did": ("confirmed", "not_done", "cannot_check")}
OPEN = ("queued", "asked")       # states still being worked on
ID = re.compile(r"^[0-9a-f]{12}$")


def clean(text, limit=600):
    """One safe line: no control characters (they could act as key presses)."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(text)).split())[:limit]


def all_claims():
    return core.load_state().get("claims", {})


def add(sid, item, how, text=""):
    """Record an answer ("answer") or a claim ("did"). Returns its id. A second click
    on the same item replaces the first while that one is still waiting to be sent."""
    cid = uuid.uuid4().hex[:12]

    def put(st):
        c = st.setdefault("claims", {})
        for k in [k for k, v in c.items() if v["sid"] == sid and v["item"] == item]:
            c.pop(k)
        c[cid] = {"sid": sid, "item": item, "how": how, "text": clean(text),
                  "state": "queued", "when": time.time(), "evidence": ""}
    core.update_state(put)
    return cid


def forget(cid):
    core.update_state(lambda st: st.setdefault("claims", {}).pop(cid, None))


def my_word(cid):
    core.update_state(lambda st: st["claims"][cid].update(state="my_word")
                      if cid in st.get("claims", {}) else None)


def file_of(cid):
    if not ID.match(cid):
        raise ValueError("bad claim id")
    return os.path.join(DIR, cid + ".json")


def message(batch):
    """The one-line message for [(id, claim), ...] of one session."""
    out = []
    for n, (cid, c) in enumerate(batch, 1):
        item = clean(c["item"], 300)
        if c["how"] == "answer":
            out.append(f"({n}) My answer to \"{item}\" is: {c['text']}. Note it, then write "
                       f'{{"verdict":"received","evidence":"what it changes"}} to {file_of(cid)}')
        else:
            said = f" I said: {c['text']}." if c["text"] else ""
            out.append(f"({n}) I say this is done: \"{item}\".{said} Don't take my word for it: "
                       "look for proof yourself, changing nothing, then write "
                       '{"verdict":"confirmed" or "not_done" or "cannot_check","evidence":'
                       f'"what you saw, or why you can\'t tell"}} to {file_of(cid)}')
    return ("From Switchboard, about things you are waiting on me for. " + " ".join(out)
            + " Use cannot_check when only I could know. Start no other work.")


def deliver(live, type_into):
    """Send queued claims to sessions that are open and free. Returns [(sid, n)] sent."""
    todo = {}
    for cid, c in all_claims().items():
        if c["state"] == "queued":
            todo.setdefault(c["sid"], []).append((cid, c))
    sent = []
    for sid, items in todo.items():
        lv = live.get(sid)
        if not lv or lv["status"] in core.WORKING or lv["status"] == "waiting":
            continue
        batch = items[:BATCH]
        core._private_dir(DIR)
        mine = []                # taken under the lock, so two windows can't send it twice

        def take(st):
            for cid, _c in batch:
                cl = st.get("claims", {}).get(cid)
                if cl and cl["state"] == "queued":
                    cl.update(state="asked", asked=time.time())
                    mine.append(cid)
        core.update_state(take)
        batch = [b for b in batch if b[0] in mine]
        if not batch:
            continue
        if type_into(lv, message(batch))[0]:
            sent.append((sid, len(batch)))
        else:
            def back(st):
                for cid, _c in batch:
                    if cid in st.get("claims", {}):
                        st["claims"][cid]["state"] = "queued"
            core.update_state(back)
    return sent


def verdict(cid, how):
    """(verdict, evidence) from its file, or None if there isn't a valid one yet."""
    path = file_of(cid)
    try:
        if os.path.islink(path) or os.path.getsize(path) > 20_000:
            return None
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("verdict") not in VERDICTS[how]:
        return None
    proof = clean(d.get("evidence") or "", 500)
    if d["verdict"] == "confirmed" and len(proof) < 8:
        return None                                   # "confirmed" must say what it saw
    return d["verdict"], proof


def collect():
    """Read verdicts that have arrived. Returns [(id, claim, verdict, evidence)]."""
    new = []
    for cid, c in all_claims().items():
        if c["state"] != "asked":
            continue
        v = verdict(cid, c["how"])
        if v:
            core.update_state(lambda st, cid=cid, v=v: st["claims"][cid].update(
                state=v[0], evidence=v[1], answered=time.time())
                if cid in st.get("claims", {}) else None)
            new.append((cid, c, *v))
    return new
