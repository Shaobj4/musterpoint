"""Hide things shaped like keys and passwords before Switchboard stores or
summarises text. Only Switchboard's own copies are affected: Claude's conversation
files are never changed. An ordinary password with no telltale words can't be spotted.
"""

import re

HIDDEN = "[hidden]"
KEYS = re.compile("|".join([
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)",
    r"\bsk-ant-[A-Za-z0-9_-]{20,}", r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}",
    r"\bgh[pousr]_[A-Za-z0-9]{30,}", r"\bgithub_pat_[A-Za-z0-9_]{30,}",
    r"\bAIza[0-9A-Za-z_-]{35}\b", r"\bAKIA[0-9A-Z]{16}\b", r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    r"\bhf_[A-Za-z0-9]{30,}", r"\btskey-[a-z]+-[A-Za-z0-9-]{10,}",
    r"\beyJ[\w-]{15,}\.[\w-]{15,}\.[\w-]{10,}"]), re.S)
IN_URL = re.compile(r"(\b[a-z][a-z0-9+.-]*://[^/\s:@]+:)[^@\s/]{3,}(?=@)", re.I)
# "password is X", "api_key = X" on one line. The value must look like a secret (a digit
# or symbol inside, 6 or more characters), so "the password is wrong" stays readable.
NAMED = re.compile(r"(?i)(\b(?:password|passwd|passphrase|pwd|secret|api[ _-]?key|"
                   r"access[ _-]?token|auth[ _-]?token)\b[\"']?[ \t]*(?:is|=|:)[ \t]*[\"'`]?)"
                   r"(?=[^\s\"'`]*[0-9!@#$%^&*_+=~?])([^\s\"'`,;]{6,})")


def redact(text):
    if not text:
        return text
    text = KEYS.sub(HIDDEN, text)
    text = IN_URL.sub(lambda m: m[1] + HIDDEN, text)
    return NAMED.sub(lambda m: m[1] + HIDDEN, text)
