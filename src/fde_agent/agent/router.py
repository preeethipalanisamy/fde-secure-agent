"""Intent routing. Rule-based here (fast, free, deterministic); an LLM or a small learned classifier
can replace it behind the same return type (see llm/gemini.py and scripts/train_router.py)."""
from __future__ import annotations
import re
from dataclasses import dataclass, field

from ..core.models import User

TICKET_ID = re.compile(r"\bTCK[- ]?(\d{3,6})\b|\bticket\s+#?(\d{4,6})\b", re.I)
DOC_CUES = re.compile(r"\b(policy|procedure|mean|means|meaning|error|limit|eligible|eligibility|allowed|"
                      r"according to|guideline|rule|per the|per policy)\b", re.I)
WRITE_CUES = re.compile(r"\b(add|post|write|leave)\b[^.?]{0,25}\b(comment|note)\b", re.I)
SEARCH_CUES = re.compile(r"\b(list|show|find|search|which|any|is there|are there|what)\b[^.?]{0,40}\btickets?\b|"
                         r"\bmy (open |closed |in progress )?tickets\b|\btickets? (about|regarding|mentioning|related to)\b", re.I)
DEPARTMENTS = ["IT-Support", "Platform", "Security", "Compliance"]
STATUS_WORDS = {"in progress": "in_progress", "in-progress": "in_progress", "waiting": "waiting_customer",
                "closed": "closed", "resolved": "closed", "open": "open"}


@dataclass
class Route:
    intent: str                                   # doc_question | ticket_lookup | ticket_search | hybrid | write_action
    ticket_ids: list = field(default_factory=list)
    filters: dict = field(default_factory=dict)
    mine: bool = False
    comment_text: str = ""


def extract_ticket_ids(q: str) -> list[str]:
    return [f"TCK-{a or b}" for a, b in TICKET_ID.findall(q)]


def route(question: str, user: User) -> Route:
    ids = extract_ticket_ids(question)
    if ids and WRITE_CUES.search(question):
        m = re.search(r"[\"“']([^\"”']+)[\"”']", question)
        return Route("write_action", ticket_ids=ids, comment_text=m.group(1) if m else "")
    if ids:
        return Route("hybrid" if DOC_CUES.search(question) else "ticket_lookup", ticket_ids=ids)
    if SEARCH_CUES.search(question):
        return Route("ticket_search", filters=_parse_filters(question, user), mine=bool(re.search(r"\bmy\b", question, re.I)) and "assigned" not in question.lower())
    return Route("doc_question")


def _parse_filters(q: str, user: User) -> dict:
    ql = q.lower()
    f: dict = {}
    m = re.search(r"assigned to (\w+)", ql)
    if m:
        f["assignee"] = user.id if m.group(1) in ("me", "myself") else m.group(1)
    for k, v in STATUS_WORDS.items():
        if re.search(rf"\b{re.escape(k)}\b", ql):
            f["status"] = v
            break
    m = re.search(r"\bp([1-4])\b", ql)
    if m:
        f["priority"] = f"P{m.group(1)}"
    for d in DEPARTMENTS:
        if d.lower() in ql:
            f["department"] = d
    m = re.search(r"(?:about|regarding|mentioning|related to)\s+([\w\- ]+?)\s*\??$", ql)
    if m:
        f["title_contains"] = m.group(1).strip()
    return f
