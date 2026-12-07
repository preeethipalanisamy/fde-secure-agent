"""Query rewriting. Offline version = glossary expansion (append synonyms, never delete words).
With a real LLM you would ask the model to rewrite the query; the interface is the same: str -> str."""
from __future__ import annotations
import re

GLOSSARY = {
    "pwd": "password", "passwd": "password", "wifi": "wi-fi wireless network", "wi-fi": "wifi wireless network",
    "mfa": "multi-factor authentication authenticator", "2fa": "multi-factor authentication",
    "vpn": "virtual private network gateway", "sla": "service level response resolution target",
    "lockout": "locked failed attempts", "locked": "lockout failed attempts", "ram": "memory",
    "mail": "email mailbox", "inbox": "mailbox email", "quota": "mailbox size limit",
    "laptop": "laptop device refresh", "stipend": "allowance claim", "hotline": "phone extension contact",
    "wipe": "data wipe decommission", "oncall": "on-call rotation", "on-call": "on-call rotation handover",
    "cab": "change advisory board", "freeze": "change freeze window",
}


def rewrite(query: str) -> str:
    extra = []
    for w in re.findall(r"[a-z0-9\-]+", query.lower()):
        if w in GLOSSARY:
            extra.append(GLOSSARY[w])
    return query if not extra else query + " " + " ".join(extra)
