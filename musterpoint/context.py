"""How full a session's context window is, read from the end of its transcript.

The number is what the last reply reported (text sent plus text written), so it is
exact for that reply. The window size isn't recorded, so it is worked out from the
model's name, and raised if a session has already gone past it.
"""

import json
import os

TAIL = 2_000_000
BIG, SMALL_WINDOW = 1_000_000, 200_000
BIG_MODELS = ("fable-5", "mythos-5", "opus-5", "opus-4-6", "opus-4-7", "opus-4-8", "sonnet-5",
              "sonnet-4-6", "haiku-5")
SMALL_MODELS = ("haiku-4", "sonnet-4", "opus-4", "claude-3")
_cache = {}


def window_for(model, tokens=0):
    """The window size, or 0 when it isn't known (a model not listed here)."""
    if tokens > SMALL_WINDOW or any(m in (model or "") for m in BIG_MODELS):
        return BIG
    return SMALL_WINDOW if any(m in (model or "") for m in SMALL_MODELS) else 0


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
    out, after = None, None
    for raw in reversed(lines):
        if b'"compact_boundary"' in raw:
            try:
                d = json.loads(raw)
            except ValueError:
                d = {}
            d = d if isinstance(d, dict) else {}
            if d.get("subtype") == "compact_boundary":     # older numbers no longer apply
                meta = d.get("compactMetadata")
                n = meta.get("postTokens") if isinstance(meta, dict) else None
                n = n if isinstance(n, (int, float)) else None
                if not n:
                    break
                after = after or n                  # keep looking, only for the model's name
        if b'"usage"' not in raw:
            continue
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        msg = d.get("message") if isinstance(d, dict) and d.get("type") == "assistant" else None
        if not isinstance(msg, dict) or d.get("isSidechain"):
            continue
        u = msg.get("usage") if isinstance(msg.get("usage"), dict) else {}
        n = sum(u.get(k) if isinstance(u.get(k), (int, float)) else 0 for k in ("input_tokens", "cache_read_input_tokens",
                                        "cache_creation_input_tokens", "output_tokens"))
        if n:
            out = {"tokens": after or n, "model": msg.get("model") or ""}
            break
    if after and not out:
        out = {"tokens": after, "model": ""}
    if out:
        out["window"] = window_for(out["model"], out["tokens"])
        out["pct"] = min(100, 100 * out["tokens"] / out["window"]) if out["window"] else None
    _cache[path] = (sig, out)
    return out
