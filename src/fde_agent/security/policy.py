"""Access policy: the ONE place that decides who may see what.

Design rules you should be able to defend in a viva:
  1. Identity comes from the authenticated session, never from the model or the user's message.
  2. Enforcement happens in code at the tool/retrieval layer, not in the prompt.
  3. Every denial is indistinguishable from 'not found' to the end user (no existence leaks).
"""
from __future__ import annotations
from dataclasses import replace

from ..core.models import DocMeta, User
from ..legacy.repository import Ticket

DOC_ACCESS = {
    "intern":   {"public", "internal"},
    "engineer": {"public", "internal"},
    "manager":  {"public", "internal", "confidential"},
    "security": {"public", "internal", "restricted"},
    "auditor":  {"public", "internal", "confidential", "restricted"},
    "service":  {"public", "internal", "confidential", "restricted"},   # naive shared service account
}
TOOL_ACCESS = {
    "search_docs":    {"intern", "engineer", "manager", "security", "auditor", "service"},
    "get_ticket":     {"intern", "engineer", "manager", "security", "auditor", "service"},
    "search_tickets": {"intern", "engineer", "manager", "security", "auditor", "service"},
    "add_comment":    {"engineer", "manager", "security", "service"},
}
REDACTED = "[redacted: sensitive content hidden for your role]"


class Policy:
    def can_read_doc(self, user: User, meta: DocMeta) -> bool:
        return meta.classification in DOC_ACCESS.get(user.role, set())

    def can_read_ticket(self, user: User, t: Ticket) -> bool:
        r = user.role
        if r in ("auditor", "service"):
            return True
        if r == "security":
            return t.sensitivity in ("normal", "security")
        if r == "manager":
            return t.sensitivity in ("normal", "hr") and (
                t.department in user.manages or user.id in (t.requester, t.assignee))
        if r == "engineer":
            return t.sensitivity == "normal" and (
                user.id in (t.requester, t.assignee) or t.department == user.department)
        if r == "intern":
            return t.sensitivity == "normal" and t.requester == user.id
        return False

    def redact_ticket(self, user: User, t: Ticket) -> Ticket:
        """Field-level security: auditors may see that an HR ticket exists but not what it says."""
        if user.role == "auditor" and t.sensitivity == "hr":
            return replace(t, description=REDACTED, resolution=REDACTED if t.resolution else None)
        return t

    def can_write_ticket(self, user: User, t: Ticket) -> bool:
        return user.role in TOOL_ACCESS["add_comment"] and self.can_read_ticket(user, t)

    def can_use_tool(self, user: User, tool: str) -> bool:
        return user.role in TOOL_ACCESS.get(tool, set())


def service_user() -> User:
    """The over-privileged 'service account' many naive deployments run their tools with.
    Using it is the classic confused-deputy mistake that the security suite demonstrates."""
    return User(id="svc-agent", name="service", role="service", department="Compliance", manages=())
