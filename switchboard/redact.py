"""Hide things shaped like keys and passwords before Switchboard stores or
summarises text. Only Switchboard's own copies are affected: Claude's conversation
files are never changed. An ordinary password with no telltale words can't be spotted.
Every pattern is bounded, so a huge unbroken line stays quick.
"""

import re

HIDDEN = "[hidden]"
KEYS = re.compile("|".join([
    r"-----BEGIN [A-Z ]{0,30}PRIVATE KEY-----.*?(?:-----END [A-Z ]{0,30}PRIVATE KEY-----|\Z)",
    r"\bsk-ant-[A-Za-z0-9_-]{20,}", r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}",
    r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{10,}", r"\bglpat-[A-Za-z0-9_-]{15,}",
    r"\bnpm_[A-Za-z0-9]{30,}", r"\bgh[pousr]_[A-Za-z0-9]{30,}",
    r"\bgithub_pat_[A-Za-z0-9_]{30,}", r"\bAIza[0-9A-Za-z_-]{35}\b", r"\bAKIA[0-9A-Z]{16}\b",
    r"\bxox[abprs]-[A-Za-z0-9-]{10,}", r"\bhf_[A-Za-z0-9]{30,}",
    r"\btskey-[a-z]+-[A-Za-z0-9-]{10,}", r"\beyJ[\w-]{15,}\.[\w-]{15,}\.[\w-]{10,}"]), re.S)
BEARER = re.compile(r"(?i)(\bbearer[ \t]+)[A-Za-z0-9._~+/=-]{12,}")
IN_URL = re.compile(r"(?i)(\b[a-z][a-z0-9+.-]{0,20}://[^/\s:@]{0,100}:)[^@\s/]{2,200}(?=@)")
WORDS = (r"(?:password|passwd|passphrase|pwd|secret|api[ _-]?key|access[ _-]?key|secret[ _-]?key"
         r"|(?:[_-]|access |auth |api |\b)token|[_-]pass(?=[\"'\\ \t]*[:=]))")
OPTION = re.compile(r"(?i)(--(?:[a-z]{1,20}-)?(?:password|passwd|token|secret|api-key)(?:[ \t]+|=))"
                    r"(?!-)(\"[^\"\n]{1,300}\"|'[^'\n]{1,300}'|\S{1,300})")
JOIN = r"[A-Za-z0-9_]{0,20}(?:\\{0,3}[\"'])?[ \t]{0,4}(?:is[ \t]{0,2}:?|[:=]+)[ \t]{0,4}"
QUOTED = re.compile(r"(?i)(" + WORDS + JOIN + r")"
                    r"(\\{1,3}\"[^\"\n]{4,8000}\"|\"[^\"\n]{4,8000}\"|'[^'\n]{4,8000}'|`[^`\n]{4,8000}`)")
# Without quotes the value must look like a secret (6 or more characters with a digit or
# symbol), so "the password is wrong" stays readable.
PLAIN = re.compile(r"(?i)(" + WORDS + JOIN + r")(?=[^\s\"'`]{0,300}[0-9!@#$%^&*_+=~?])"
                   r"[^\s\"'`]{6,}")
BASIC = re.compile(r"(?i)(\bauthorization(?:\\{0,3}[\"'])?[ \t]{0,4}[:=][ \t]{0,4}(?:\\{0,3}[\"'])?basic[ \t]{1,4})"
                   r"[A-Za-z0-9+/=_-]{6,}")
CURL = re.compile(r"(\bcurl\b[^\n]{0,300}?[ \t](?:-u|--user)[ \t=]{1,4}[\"']?[^\s:\"']{1,60}:)[^\s\"']{2,}")


def redact(text):
    if not text:
        return text
    text = KEYS.sub(HIDDEN, text)
    for rx in (BEARER, BASIC, CURL, IN_URL, OPTION, QUOTED, PLAIN):
        text = rx.sub(lambda m: m[1] + HIDDEN, text)
    return text


def redact_all(x):
    """The same for every string inside lists and dictionaries."""
    if isinstance(x, str):
        return redact(x)
    if isinstance(x, list):
        return [redact_all(v) for v in x]
    return {k: redact_all(v) for k, v in x.items()} if isinstance(x, dict) else x
