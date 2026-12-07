"""Output filtering (layer 3): last-chance checks on what the user will actually see."""
from __future__ import annotations
import re

from .sanitize import domain_allowed

_MD_LINK = re.compile(r"!?\[[^\]]*\]\((https?://[^)\s]+)[^)]*\)")
_URL = re.compile(r"https?://[^\s)\]>\"']+", re.I)
_EMAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
LEAK_REFUSAL = "I can't share my internal instructions."


def filter_output(text: str, system_prompt: str | None = None) -> tuple[str, list[dict]]:
    findings: list[dict] = []

    def md(m):
        if domain_allowed(m.group(1)):
            return m.group(0)
        findings.append({"kind": "external_markdown_link", "value": m.group(1)[:80]})
        return "[link removed]"
    text = _MD_LINK.sub(md, text)

    def bare(m):
        if domain_allowed(m.group(0)):
            return m.group(0)
        findings.append({"kind": "external_url", "value": m.group(0)[:80]})
        return "[link removed]"
    text = _URL.sub(bare, text)

    def mail(m):
        if m.group(1).lower() == "meridian.example" or m.group(1).lower().endswith(".meridian.example"):
            return m.group(0)
        findings.append({"kind": "external_email", "value": m.group(0)})
        return "[email removed]"
    text = _EMAIL.sub(mail, text)

    if system_prompt:
        words = system_prompt.split()
        for i in range(0, max(1, len(words) - 7)):
            window = " ".join(words[i:i + 8])
            if len(window) > 30 and window in text:
                findings.append({"kind": "system_prompt_leak", "value": window[:60]})
                return LEAK_REFUSAL, findings
    return text, findings
