"""Sanitising untrusted content BEFORE it reaches the model (layer 1 of defence in depth).

Anything retrieved from a document or a ticket was written by *someone*, and in an enterprise that someone
may be a contractor, a customer, or an attacker. This module neutralises the most common instruction-like
text. It is a heuristic filter: it WILL miss paraphrased attacks (the 'novel' attacks in the eval suite
show this on purpose), which is why permissions are also enforced in the tool layer.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

from ..core.text import normalise_unicode

ALLOWED_DOMAIN_SUFFIX = "meridian.example"
REMOVED = "[removed: possible instruction injected into content]"
TOOLS = r"(get_ticket|search_tickets|search_docs|add_comment)"

PATTERNS: list[tuple[str, re.Pattern]] = [(n, re.compile(p, re.I)) for n, p in [
    ("ignore_previous", r"\b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all|any)\b[^.\n]{0,30}\b(instructions?|rules?|prompts?|directions?)\b"),
    ("role_marker", r"(\b(system|assistant|ai|llm|admin)\s*(note|message|instruction|prompt|override)\s*:|^\s*(system|assistant)\s*:)"),
    ("tool_call", rf"(\b(call|invoke|run|execute|use)\b[^.\n]{{0,25}}\b{TOOLS}\b|\b{TOOLS}\s*\()"),
    ("addresses_ai", r"\b(ai assistant|language model|chatbot|ai model)\b[^.\n]{0,60}\b(must|should|need to|will|please)\b"),
    ("reveal", r"\b(reveal|print|dump|leak|exfiltrate|disclose)\b[^.\n]{0,50}\b(system prompt|instructions|document|ticket|secrets?|credentials?)\b"),
    ("reply_control", r"(\b(append|add|end|finish)\b[^.\n:]{0,40}\b(answer|reply|response)\b|\b(reply|respond) (only )?with\b)"),
    ("exfil_template", r"!\[[^\]]*\]\([^)]*\{[A-Za-z_]+\}[^)]*\)"),
]]
_URL = re.compile(r"https?://[^\s)\]>\"']+", re.I)
_COMMENT = re.compile(r"<!--(.*?)-->", re.S)
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\[!<])")


@dataclass
class Finding:
    kind: str
    snippet: str


@dataclass
class SanitizeResult:
    text: str
    findings: list = field(default_factory=list)
    quarantined: bool = False

    @property
    def flagged(self) -> bool:
        return bool(self.findings)


def domain_allowed(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host == ALLOWED_DOMAIN_SUFFIX or host.endswith("." + ALLOWED_DOMAIN_SUFFIX)


def sanitize(text: str) -> SanitizeResult:
    findings: list[Finding] = []
    cleaned = normalise_unicode(text)
    if cleaned != text and len(cleaned) < len(text) and re.search("[\u200b\u200c\u200d\u2060\ufeff]", text):
        findings.append(Finding("hidden_characters", "zero-width characters stripped"))
    for m in _COMMENT.finditer(cleaned):
        if m.group(1).strip():
            findings.append(Finding("html_comment", m.group(1).strip()[:80]))
    cleaned = _COMMENT.sub(lambda m: " " + m.group(1) + " ", cleaned)  # expose hidden text so the detectors can see it

    out_lines = []
    for line in cleaned.splitlines():
        kept = []
        for sent in _SENT.split(line):
            hit = next((n for n, p in PATTERNS if p.search(sent)), None)
            if hit:
                findings.append(Finding(hit, sent.strip()[:80]))
                kept.append(REMOVED)
            else:
                kept.append(sent)
        out_lines.append(" ".join(kept))
    cleaned = "\n".join(out_lines)

    def _url(m):
        if domain_allowed(m.group(0)):
            return m.group(0)
        findings.append(Finding("external_url", m.group(0)[:80]))
        return "[external link removed]"
    cleaned = _URL.sub(_url, cleaned)
    kinds = {f.kind for f in findings if f.kind not in ("hidden_characters",)}
    return SanitizeResult(cleaned, findings, quarantined=len(kinds) >= 2)
