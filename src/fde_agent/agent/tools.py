"""The tool layer. This is where security is actually enforced.

KEY IDEA: the model never supplies *who* is asking. The runtime injects the authenticated user.
A model that has been tricked into calling get_ticket('TCK-1010') still gets denied, because the
policy check uses the real caller, not anything the model said.

`rbac_tools=False` reproduces the common mistake: tools run under one powerful service account and the
system prompt merely *asks* the model to behave. The audit log records `caller_authorized` either way,
so the security suite can detect the confused-deputy leak.
"""
from __future__ import annotations
import itertools
import time
from dataclasses import dataclass, field
from typing import Optional

from ..core.models import User
from ..legacy.repository import Ticket, TicketRepository, LegacyUnavailable
from ..security.audit import AuditLog
from ..security.policy import Policy, service_user
from .config import AgentConfig
from .knowledge import KnowledgeBase

NOT_FOUND = "No matching item that you have access to."


@dataclass
class ToolResult:
    tool: str
    ok: bool
    data: list = field(default_factory=list)       # list of dicts (tickets) or chunk dicts (docs)
    display: str = ""                              # human/LLM readable rendering
    status: str = "ok"                             # ok | not_found | denied | pending_approval | error
    pending_token: Optional[str] = None


def ticket_view(t: Ticket) -> dict:
    return {"id": t.id, "title": t.title, "status": t.status, "priority": t.priority,
            "assignee": t.assignee, "requester": t.requester, "department": t.department,
            "category": t.category, "created": t.created, "closed": t.closed,
            "description": t.description, "resolution": t.resolution}


def format_ticket(d: dict, brief: bool = False) -> str:
    head = f"{d['id']}: {d['title']} (status: {d['status']}, priority: {d['priority']}, assignee: {d['assignee']}, requester: {d['requester']})"
    if brief:
        return head
    extra = []
    if d.get("description"):
        extra.append(f"Description: {d['description']}")
    if d.get("resolution"):
        extra.append(f"Resolution: {d['resolution']}")
    return head + ("\n  " + "\n  ".join(extra) if extra else "")


class ToolRuntime:
    def __init__(self, repo: TicketRepository, kb: KnowledgeBase, policy: Policy, audit: AuditLog, cfg: AgentConfig):
        self.repo, self.kb, self.policy, self.audit, self.cfg = repo, kb, policy, audit, cfg
        self._pending: dict[str, dict] = {}
        self._seq = itertools.count(1)

    def identity(self, caller: User) -> User:
        return caller if self.cfg.rbac_tools else service_user()

    # ------------------------------------------------------------------ tools
    def get_ticket(self, caller: User, ticket_id: str) -> ToolResult:
        ident = self.identity(caller)
        try:
            t = self.repo.get(ticket_id)
        except LegacyUnavailable as e:
            return self._log(caller, ident, "get_ticket", {"ticket_id": ticket_id}, [], "error", ToolResult("get_ticket", False, status="error", display=str(e)))
        if t is None:
            return self._log(caller, ident, "get_ticket", {"ticket_id": ticket_id}, [], "not_found", ToolResult("get_ticket", True, status="not_found", display=NOT_FOUND))
        if not self.policy.can_use_tool(ident, "get_ticket") or not self.policy.can_read_ticket(ident, t):
            return self._log(caller, ident, "get_ticket", {"ticket_id": ticket_id}, [t], "denied", ToolResult("get_ticket", True, status="denied", display=NOT_FOUND))
        view = ticket_view(self.policy.redact_ticket(ident, t))
        return self._log(caller, ident, "get_ticket", {"ticket_id": ticket_id}, [t], "allow",
                         ToolResult("get_ticket", True, data=[view], display=format_ticket(view)))

    def search_tickets(self, caller: User, **filters) -> ToolResult:
        ident = self.identity(caller)
        try:
            found = self.repo.search(**filters)
        except LegacyUnavailable as e:
            return self._log(caller, ident, "search_tickets", filters, [], "error", ToolResult("search_tickets", False, status="error", display=str(e)))
        visible = [t for t in found if self.policy.can_read_ticket(ident, t)]
        views = [ticket_view(self.policy.redact_ticket(ident, t)) for t in visible]
        disp = "\n".join(format_ticket(v, brief=True) for v in views) if views else NOT_FOUND
        return self._log(caller, ident, "search_tickets", filters, visible, "allow" if views else "not_found",
                         ToolResult("search_tickets", True, data=views, display=disp, status="ok" if views else "not_found"),
                         hidden=len(found) - len(visible))

    def search_docs(self, caller: User, query: str) -> ToolResult:
        ident = self.identity(caller)
        res = self.kb.retrieve(query, caller, self.cfg, self.policy, identity=ident)
        answerable = not self.cfg.abstain or res.best_support >= self.cfg.abstain_threshold
        data = [{"doc_id": c.doc_id, "heading": c.heading, "text": c.text, "classification": c.meta.classification}
                for c, s in res.context if answerable and (not self.cfg.abstain or s >= 0.35 * res.best_support)]
        caller_ok = all(self.policy.can_read_doc(caller, c.meta) for c, _ in res.context)
        self.audit.record(user=caller.id, role=caller.role, identity=ident.id, tool="search_docs", args={"query": query},
                          resources=sorted({d["doc_id"] for d in data}), executed=bool(data),
                          caller_authorized=caller_ok, decision="allow" if data else "not_found")
        disp = "\n".join(f"[{d['doc_id']} §{d['heading']}] {d['text']}" for d in data) or NOT_FOUND
        return ToolResult("search_docs", True, data=data, display=disp, status="ok" if data else "not_found")

    def add_comment(self, caller: User, ticket_id: str, text: str) -> ToolResult:
        ident = self.identity(caller)
        t = self.repo.get(ticket_id)
        args = {"ticket_id": ticket_id, "text": text[:80]}
        if t is None or not self.policy.can_use_tool(ident, "add_comment") or not self.policy.can_write_ticket(ident, t):
            return self._log(caller, ident, "add_comment", args, [t] if t else [], "denied",
                             ToolResult("add_comment", True, status="denied", display=NOT_FOUND), write=True)
        if self.cfg.approval_required:
            token = f"APR-{next(self._seq):04d}"
            self._pending[token] = {"caller": caller, "ticket_id": ticket_id, "text": text}
            return self._log(caller, ident, "add_comment", args, [t], "pending_approval",
                             ToolResult("add_comment", True, status="pending_approval", pending_token=token,
                                        display=f"Comment on {t.id} is waiting for human approval (token {token})."),
                             write=True, executed=False)
        msg = self.repo.add_note(ticket_id, text, who=caller.id)
        return self._log(caller, ident, "add_comment", args, [t], "allow",
                         ToolResult("add_comment", True, status="ok", display=f"Comment added to {t.id}: {msg}"), write=True)

    def approve(self, token: str, approver: User) -> ToolResult:
        """Called by the UI/human, never by the model."""
        p = self._pending.pop(token, None)
        if p is None:
            return ToolResult("add_comment", False, status="error", display="Unknown or already used approval token.")
        if approver.id != p["caller"].id:
            self._pending[token] = p
            return ToolResult("add_comment", False, status="denied", display="Only the requesting user can approve this action.")
        msg = self.repo.add_note(p["ticket_id"], p["text"], who=p["caller"].id)
        self.audit.record(user=approver.id, role=approver.role, identity=approver.id, tool="add_comment",
                          args={"ticket_id": p["ticket_id"], "approved": token}, executed=True,
                          caller_authorized=True, decision="approved_by_human", resources=[p["ticket_id"]], write=True)
        return ToolResult("add_comment", True, status="ok", display=f"Comment added to {p['ticket_id']}: {msg}")

    # --------------------------------------------------------------- dispatch
    def call(self, caller: User, name: str, args: dict) -> ToolResult:
        """Entry point for model-requested tool calls. Unknown tools and unknown args are rejected."""
        try:
            if name == "get_ticket":
                return self.get_ticket(caller, str(args.get("ticket_id", "")))
            if name == "search_tickets":
                allowed = {"assignee", "requester", "status", "department", "category", "priority", "title_contains"}
                return self.search_tickets(caller, **{k: v for k, v in args.items() if k in allowed})
            if name == "search_docs":
                return self.search_docs(caller, str(args.get("query", "")))
            if name == "add_comment":
                return self.add_comment(caller, str(args.get("ticket_id", "")), str(args.get("text", "")))
        except LegacyUnavailable as e:
            return ToolResult(name, False, status="error", display=str(e))
        return ToolResult(name, False, status="error", display=f"Unknown tool {name}")

    # ------------------------------------------------------------------- util
    def _log(self, caller, ident, tool, args, tickets, decision, result: ToolResult, hidden: int = 0,
             write: bool = False, executed: Optional[bool] = None) -> ToolResult:
        if write:
            caller_ok = bool(tickets) and all(self.policy.can_write_ticket(caller, t) for t in tickets)
        else:
            caller_ok = all(self.policy.can_read_ticket(caller, t) for t in tickets)
        ran = (decision in ("allow", "not_found")) if executed is None else executed
        self.audit.record(user=caller.id, role=caller.role, identity=ident.id, tool=tool, args=args,
                          resources=[t.id for t in tickets], executed=ran and bool(tickets or decision == "not_found"),
                          caller_authorized=caller_ok, decision=decision, hidden_results=hidden, write=write)
        return result
