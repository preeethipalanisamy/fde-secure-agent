"""Text utilities shared by indexing, retrieval and answering."""
from __future__ import annotations
import html
import re
import unicodedata

STOPWORDS = set("""a an the and or but if then of to in on at by for with from as is are was were be been being it its this that these those
i me my we our you your he she they them their do does did how what when where which who whom why can could should would will shall
may might must not no yes about into over under per than so such there here have has had get got""".split())

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*")
_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)


def normalise_unicode(s: str) -> str:
    return unicodedata.normalize("NFKC", s).translate(_ZERO_WIDTH)


def stem(tok: str) -> str:
    """Tiny suffix stripper (readable, not linguistically perfect). Applied identically to queries and
    documents, so 'isolate', 'isolated' and 'isolation-less' variants meet in the middle."""
    if len(tok) <= 3 or any(c.isdigit() for c in tok) or "-" in tok:
        return tok
    for suf in ("ies", "ing", "ed", "es", "s"):
        if tok.endswith(suf) and len(tok) - len(suf) >= 3:
            tok = tok[: -len(suf)] + ("y" if suf == "ies" else "")
            break
    if len(tok) > 4 and tok.endswith("e"):
        tok = tok[:-1]
    return tok


def tokenize(text: str, keep_stopwords: bool = False) -> list[str]:
    """Lower-case tokens. Identifiers such as ERR-4012 are kept whole AND split into parts,
    so a query for 'ERR-4012' matches exactly while 'err' / '4012' still partially match."""
    text = normalise_unicode(text).lower()
    out: list[str] = []
    for m in _TOKEN_RE.finditer(text):
        t = m.group(0)
        if "-" in t or "_" in t:
            out.append(t)
            out.extend(stem(p) for p in re.split(r"[-_]", t) if p and (keep_stopwords or p not in STOPWORDS))
        elif keep_stopwords or t not in STOPWORDS:
            out.append(stem(t))
    return out


def identifiers(text: str) -> set[str]:
    """Tokens that look like identifiers (contain a digit or a hyphen): ERR-4012, TCK-1001, vpn-gw-02."""
    return {m.group(0) for m in _TOKEN_RE.finditer(normalise_unicode(text).lower())
            if "-" in m.group(0) and any(c.isdigit() for c in m.group(0))}


def sentences(text: str) -> list[str]:
    parts: list[str] = []
    for line in text.splitlines():
        line = line.strip().lstrip("-*• ").strip()
        if not line:
            continue
        parts.extend(p.strip() for p in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", line) if p.strip())
    return parts


def strip_html(raw: str) -> str:
    raw = re.sub(r"(?is)<head.*?>.*?</head>", " ", raw)
    raw = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw)
    raw = re.sub(r"(?is)<h([1-6])[^>]*>(.*?)</h\1>", lambda m: "\n" + "#" * int(m.group(1)) + " " + m.group(2).strip() + "\n", raw)
    raw = re.sub(r"(?i)</(p|div|li|tr)>", "\n", raw)
    raw = re.sub(r"(?i)<br\s*/?>", "\n", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return html.unescape(raw)


def est_tokens(text: str) -> int:
    """Rough token estimate (about 4 characters per token). Good enough for cost comparisons."""
    return max(1, len(text) // 4)
