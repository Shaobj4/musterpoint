"""Suggested next messages for a session. Only ever suggestions: you see, edit and
send them yourself."""

from . import claims, context, core

FULL = 80


def suggest(s, lv, st=None):
    """[(label, message)] for an open session, most useful first."""
    st = st or core.load_state()
    rec, _stale = core.cached_summary(s)
    summ = rec["summary"] if rec else {}
    left = [claims.clean(x, 160) for x in core.real_items(summ.get("outstanding"))][:6]
    wait = [claims.clean(x, 160) for x in core.waiting_items(s, st)][:6]
    c = context.read(s["path"])
    out = []
    if c and c["pct"] >= FULL:
        out.append((f"Hand over ({c['pct']:.0f}% full)",
                    "You are nearly out of context. Write a complete handover file: what was asked, "
                    "decided and why, done, unfinished, and waiting on me. Check it against the "
                    "conversation, tell me where it is, then stop."))
    if wait:
        out.append(("Ask me one at a time",
                    "Ask me what you are waiting on, one question at a time, each with your "
                    "default: " + "; ".join(wait)))
    if left:
        out.append(("Carry on with what's left",
                    "Please carry on with what is left: " + "; ".join(left)
                    + ". Test each one before you call it done, and show me the proof."))
    out.append(("Primer: where are we?",
                "Remind me where this session stands: what it is for, what is done and proven, what "
                "is left, what you need from me (with defaults), and your next step. Then wait."))
    out.append(("Pause", "Please pause: write a note of where you are and what is left, then stop."))
    return out
