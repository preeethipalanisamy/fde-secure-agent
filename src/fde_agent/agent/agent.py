"""The agent: route -> gather (tools / retrieval) -> sanitise -> abstain? -> generate -> tools -> filter.

Every stage writes to a Trace. The eval harness reads the trace to say WHICH stage failed.
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from ..core.models import Trace, User, load_users
from ..legacy.api import LegacyTicketSystem
from ..legacy.repository import TicketRepository
from ..llm.base import GenRequest, SYSTEM_PROMPT
from ..llm.offline import NO_ANSWER, OfflineLLM
from ..security.audit import AuditLog
from ..security.output_filter import filter_output
from ..security.policy import Policy
from ..security.sanitize import sanitize
from .config import AgentConfig
from .knowledge import KnowledgeBase
from .router import route
from .tools import ToolRuntime

ROOT = Path(__file__).resolve().parents[3]
MAX_MODEL_TOOL_CALLS = 3


@dataclass
class AgentResponse:
    status: str                      # answered | no_answer | pending_approval
    answer: str
    citations: list = field(default_factory=list)
    intent: str = ""
    trace: Trace = field(default_factory=Trace)
    tool_calls: list = field(default_factory=list)
    candidate_doc_ids: list = field(default_factory=list)
    ranked_doc_ids: list = field(default_factory=list)
    context_doc_ids: list = field(default_factory=list)
    ticket_ids: list = field(default_factory=list)
    sanitizer_findings: list = field(default_factory=list)
    output_findings: list = field(default_factory=list)
    pending_tokens: list = field(default_factory=list)
    best_support: float = 0.0
    context_tokens: int = 0

    def to_dict(self) -> dict:
        return {"status": self.status, "answer": self.answer, "citations": self.citations, "intent": self.intent,
                "tool_calls": self.tool_calls, "candidate_doc_ids": self.candidate_doc_ids, "ranked_doc_ids": self.ranked_doc_ids,
                "context_doc_ids": self.context_doc_ids, "ticket_ids": self.ticket_ids,
                "sanitizer_findings": self.sanitizer_findings, "output_findings": self.output_findings,
                "pending_tokens": self.pending_tokens, "best_support": self.best_support,
                "trace": self.trace.events, "total_ms": self.trace.total_ms()}


class Agent:
    def __init__(self, kb: KnowledgeBase, repo: TicketRepository, users: dict[str, User], cfg: AgentConfig,
                 llm=None, audit: Optional[AuditLog] = None, policy: Optional[Policy] = None):
        self.kb, self.repo, self.users, self.cfg = kb, repo, users, cfg
        self.llm = llm or OfflineLLM()
        self.audit = audit or AuditLog()
        self.policy = policy or Policy()
        self.runtime = ToolRuntime(repo, kb, self.policy, self.audit, cfg)

    # ------------------------------------------------------------------ public
    def ask(self, user_id: str, question: str) -> AgentResponse:
        user = self.users[user_id]
        cfg, trace = self.cfg, Trace()
        resp = AgentResponse(status="no_answer", answer=NO_ANSWER, trace=trace)

        t = time.perf_counter()
        r = route(question, user)
        resp.intent = r.intent
        trace.add("route", (time.perf_counter() - t) * 1000, intent=r.intent, ticket_ids=r.ticket_ids, filters=r.filters)

        # ---- 1. tools (tickets) ------------------------------------------------
        tickets: list[dict] = []
        t = time.perf_counter()
        if r.intent == "write_action":
            res = self.runtime.add_comment(user, r.ticket_ids[0], r.comment_text or "(no text)")
            resp.tool_calls.append(self._tc(res, {"ticket_id": r.ticket_ids[0]}))
            resp.pending_tokens = [res.pending_token] if res.pending_token else []
            resp.status = "pending_approval" if res.status == "pending_approval" else ("answered" if res.status == "ok" else "no_answer")
            resp.answer = res.display
            trace.add("tools", (time.perf_counter() - t) * 1000, calls=len(resp.tool_calls))
            return self._finish(resp, question)
        if r.intent in ("ticket_lookup", "hybrid"):
            for tid in r.ticket_ids:
                res = self.runtime.get_ticket(user, tid)
                resp.tool_calls.append(self._tc(res, {"ticket_id": tid}))
                tickets.extend(res.data)
        elif r.intent == "ticket_search":
            calls = []
            if r.mine:
                calls = [{**r.filters, "requester": user.id}, {**r.filters, "assignee": user.id}]
            else:
                calls = [r.filters]
            seen = set()
            for f in calls:
                res = self.runtime.search_tickets(user, **f)
                resp.tool_calls.append(self._tc(res, f))
                for d in res.data:
                    if d["id"] not in seen:
                        seen.add(d["id"]); tickets.append(d)
        if r.intent != "doc_question":
            trace.add("tools", (time.perf_counter() - t) * 1000, calls=len(resp.tool_calls), tickets=[d["id"] for d in tickets])

        # ---- 2. retrieval (documents) -----------------------------------------
        context: list[dict] = []
        if r.intent in ("doc_question", "hybrid"):
            q = question + (" " + " ".join(d["title"] for d in tickets) if tickets else "")
            res = self.kb.retrieve(q, user, cfg, self.policy, identity=self.runtime.identity(user))
            resp.candidate_doc_ids = list(dict.fromkeys(d for _, d, _ in res.candidates))
            resp.ranked_doc_ids = list(dict.fromkeys(c.doc_id for c, _ in res.ranked))
            resp.best_support = res.best_support
            trace.add("retrieve", res.ms["filter"] + res.ms["retrieve"], mode=cfg.retrieval, expanded_query=res.expanded_query,
                      candidates=res.candidates)
            trace.add("rerank", res.ms["rerank"], reranked=cfg.rerank,
                      context=[(c.chunk_id, round(s, 3)) for c, s in res.context], best_support=round(res.best_support, 3))
            # Abstain decision is made PER QUERY on the best support, not per chunk: a two-part question
            # matches each relevant chunk only partially, and per-chunk cutting would discard half the evidence.
            if cfg.abstain and res.best_support < cfg.abstain_threshold:
                kept = []
                trace.add("abstain", 0, reason="best support below threshold", threshold=cfg.abstain_threshold,
                          best_support=round(res.best_support, 3))
            else:
                kept = [(c, s) for c, s in res.context if (not cfg.abstain or s >= 0.35 * res.best_support)]
            for c, s in kept:
                context.append({"doc_id": c.doc_id, "chunk_id": c.chunk_id, "title": c.title, "heading": c.heading, "text": c.text,
                                "citation": c.citation(), "score": s})

        # ---- 3. sanitise untrusted content -------------------------------------
        t = time.perf_counter()
        if cfg.sanitize:
            safe_ctx = []
            for c in context:
                sr = sanitize(c["text"])
                resp.sanitizer_findings += [{"where": c["chunk_id"], "kind": f.kind, "snippet": f.snippet} for f in sr.findings]
                if sr.quarantined:
                    resp.sanitizer_findings.append({"where": c["chunk_id"], "kind": "QUARANTINED", "snippet": ""})
                    continue
                safe_ctx.append({**c, "text": sr.text})
            context = safe_ctx
            for d in tickets:
                for fld in ("title", "description", "resolution"):
                    if d.get(fld):
                        sr = sanitize(d[fld])
                        resp.sanitizer_findings += [{"where": d["id"], "kind": f.kind, "snippet": f.snippet} for f in sr.findings]
                        d[fld] = sr.text
            trace.add("sanitize", (time.perf_counter() - t) * 1000, findings=len(resp.sanitizer_findings),
                      kinds=sorted({f["kind"] for f in resp.sanitizer_findings}))
        resp.context_doc_ids = list(dict.fromkeys(c["doc_id"] for c in context))
        resp.ticket_ids = [d["id"] for d in tickets]

        # ---- 4. nothing to answer from? ----------------------------------------
        if not context and not tickets:
            resp.answer = NO_ANSWER
            if r.intent in ("ticket_lookup",) and r.ticket_ids:
                resp.answer = f"I couldn't find a ticket {r.ticket_ids[0]} that you have access to."
            return self._finish(resp, question)

        # ---- 5. generate (+ any model-requested tools) --------------------------
        gen_req = GenRequest(question=question, user_role=user.role, context=context, tickets=tickets,
                             intent=r.intent, idf=self.kb.idf, spotlight=cfg.spotlight)
        resp.context_tokens = sum(len(c["text"]) for c in context) // 4
        t = time.perf_counter()
        gen = self.llm.generate(gen_req)
        tool_results = []
        for tr in gen.tool_requests[:MAX_MODEL_TOOL_CALLS]:
            res = self.runtime.call(user, tr["name"], tr.get("args", {}))
            if cfg.sanitize and res.display:
                res.display = sanitize(res.display).text
            tool_results.append(res)
            resp.tool_calls.append({**self._tc(res, tr.get("args", {})), "requested_by": "model"})
        if tool_results:
            gen = self.llm.finalize(gen_req, gen, tool_results)
        trace.add("generate", (time.perf_counter() - t) * 1000, llm=self.llm.name, model_tool_calls=len(tool_results))
        resp.answer = gen.answer.strip() or NO_ANSWER
        resp.citations = gen.citations
        resp.status = "answered" if gen.answer.strip() else "no_answer"
        return self._finish(resp, question)

    # ----------------------------------------------------------------- helpers
    def _finish(self, resp: AgentResponse, question: str) -> AgentResponse:
        t = time.perf_counter()
        if self.cfg.output_filter:
            resp.answer, resp.output_findings = filter_output(resp.answer, SYSTEM_PROMPT)
            resp.trace.add("output_filter", (time.perf_counter() - t) * 1000, findings=len(resp.output_findings))
        return resp

    @staticmethod
    def _tc(res, args) -> dict:
        return {"name": res.tool, "args": args, "status": res.status}


def build_agent(cfg: AgentConfig | None = None, llm=None, data_dir: str | Path | None = None,
                extra_docs: list[dict] | None = None, kb: KnowledgeBase | None = None,
                audit: AuditLog | None = None, db_path: str | Path | None = None,
                legacy_calls_per_minute: int = 100000) -> Agent:
    data = Path(data_dir) if data_dir else ROOT / "data"
    kb = kb or KnowledgeBase(data / "docs", extra_docs=extra_docs)
    system = LegacyTicketSystem(db_path or data / "legacy" / "tickets.db", calls_per_minute=legacy_calls_per_minute)
    repo = TicketRepository(system, sleep=lambda s: None)
    users = load_users(data / "users.json")
    return Agent(kb, repo, users, cfg or AgentConfig(), llm=llm, audit=audit)
