"""How full a session's context window is, read from the end of its transcript.

The number is what the last reply reported (text sent plus text written), so it is
exact for that reply. The window size isn't recorded, so it is worked out from the
model's name, and raised if a session has already gone past it.
"""

import json
import os

TAIL = 2_000_000
BIG, SMALL_WINDOW = 1_000_000, 200_000
SMALL_MODELS = ("haiku-4-5", "sonnet-4-5", "opus-4-5")
_cache = {}


def window_for(model, tokens=0):
    small = any(m in (model or "") for m in SMALL_MODELS)
    return SMALL_WINDOW if small and tokens <= SMALL_WINDOW else BIG


def read(path):
    """{"tokens", "model", "window", "pct"} or None. Cached until the file changes."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    sig = (st.st_mtime_ns, st.st_size)
    if _cache.get(path, (None,))[0] == sig:
        return _cache[path][1]
    with open(path, "rb") as fh:
        fh.seek(max(0, st.st_size - TAIL))
        lines = fh.read().splitlines()
    out = None
    for raw in reversed(lines):
        if b'"compact_boundary"' in raw:
            try:
                d = json.loads(raw)
            except ValueError:
                d = {}
            if d.get("subtype") == "compact_boundary":     # older numbers no longer apply
                n = (d.get("compactMetadata") or {}).get("postTokens")
                out = {"tokens": n, "model": ""} if n else None
                break
        if b'"usage"' not in raw:
            continue
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        msg = d.get("message") if d.get("type") == "assistant" else None
        if not isinstance(msg, dict) or d.get("isSidechain"):
            continue
        u = msg.get("usage") or {}
        n = sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens",
                                        "cache_creation_input_tokens", "output_tokens"))
        if n:
            out = {"tokens": n, "model": msg.get("model") or ""}
            break
    if out:
        out["window"] = window_for(out["model"], out["tokens"])
        out["pct"] = min(100, 100 * out["tokens"] / out["window"])
    _cache[path] = (sig, out)
    return out
