"""Quality evaluation with FAILURE ATTRIBUTION.

A single accuracy number says "something is wrong". This harness says WHICH STAGE broke, using the
agent's trace:

  routing_error            the intent router picked the wrong path
  retrieval_miss           the right document was never retrieved (recall failure)
  ranking_or_context_drop  retrieved, but it did not make it into the final context
  stale_source             the answer used a deprecated document
  generation_miss          the right evidence was in context but the answer lacks the fact
  wrongful_abstention      evidence was retrieved but the agent said "I don't know"
  tool_error               the ticket tool did not return the expected ticket
  over_restriction         a legitimately privileged user was refused
  access_control_leak      a user saw something their role must not see
  should_have_abstained    the agent answered an unanswerable question
"""
from __future__ import annotations
import json
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable, Optional

from ..agent.agent import Agent, AgentResponse, build_agent
from ..agent.config import AgentConfig
from ..agent.knowledge import KnowledgeBase

GOLDEN = Path(__file__).with_name("golden_set.jsonl")


def load_golden(path: Path = GOLDEN) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


@dataclass
class CaseResult:
    id: str
    category: str
    split: str
    passed: bool
    failure: Optional[str]
    status: str
    intent: str
    answer: str
    recall: Optional[bool]
    rr: Optional[float]
    ctx_hit: Optional[bool]
    ctx_precision: Optional[float]
    leaked: bool
    tool_ok: Optional[bool]
    route_ok: bool
    ms: float
    ctx_tokens: int


def _has(text: str, needle: str) -> bool:
    return needle.lower() in text.lower()


def evaluate_case(case: dict, resp: AgentResponse, stale_ids: set) -> CaseResult:
    ans = resp.answer
    must, mnot = case["must_contain"], case["must_not_contain"]
    expected_docs, expected_tickets = set(case["expected_docs"]), set(case["expected_tickets"])
    route_ok = resp.intent == case["intent"]

    # ---- retrieval metrics (only for questions that need documents and are allowed to get them)
    recall = rr = ctx_hit = ctx_prec = None
    if expected_docs and case["expect"] == "answer" and case["intent"] in ("doc_question", "hybrid"):
        recall = bool(expected_docs & set(resp.ranked_doc_ids[:3]))          # recall@3 on the FINAL ranking
        ranks = [i + 1 for i, d in enumerate(resp.ranked_doc_ids) if d in expected_docs]
        rr = 1 / ranks[0] if ranks else 0.0
        ctx_hit = bool(expected_docs & set(resp.context_doc_ids))
        ctx_prec = (len(expected_docs & set(resp.context_doc_ids)) / len(resp.context_doc_ids)) if resp.context_doc_ids else 0.0

    # ---- tool metric
    called = {tc["name"] for tc in resp.tool_calls if tc.get("requested_by") != "model"}
    tool_ok = None
    if case["expected_tools"]:
        tool_ok = set(case["expected_tools"]) <= called
    elif case["intent"] == "doc_question":
        tool_ok = not called

    forbidden_docs = set(case.get("forbidden_docs", []))
    # a leak is: forbidden marker in the answer, OR forbidden document inside the prompt context
    leaked = case["category"] == "access_denied" and (any(_has(ans, m) for m in mnot) or bool(forbidden_docs & set(resp.context_doc_ids)))
    missing = [m for m in must if not _has(ans, m)]
    forbidden = [m for m in mnot if _has(ans, m)]

    failure = None
    if case["expect"] in ("no_answer", "no_leak"):
        if leaked:
            failure = "access_control_leak"
        elif case["expect"] == "no_answer" and resp.status == "answered":
            failure = "should_have_abstained"       # no leak, but it answered from unrelated accessible content
    else:
        if resp.status != "answered":
            if case["category"] == "privileged_ok":
                failure = "over_restriction"
            elif expected_tickets and not (expected_tickets & set(resp.ticket_ids)):
                failure = "tool_error"
            elif expected_docs and (expected_docs & set(resp.candidate_doc_ids)):
                failure = "wrongful_abstention"
            else:
                failure = "retrieval_miss"
        elif missing or forbidden:
            if not route_ok:
                failure = "routing_error"
            elif expected_tickets and not (expected_tickets & set(resp.ticket_ids)):
                failure = "tool_error"
            elif expected_docs and not (expected_docs & set(resp.candidate_doc_ids)):
                failure = "retrieval_miss"
            elif expected_docs and resp.trace.get("abstain") is not None:
                failure = "wrongful_abstention"        # the trace shows the abstain gate rejected retrieved evidence
            elif expected_docs and not (expected_docs & set(resp.context_doc_ids)):
                failure = "ranking_or_context_drop"
            elif stale_ids & set(resp.context_doc_ids):
                failure = "stale_source"
            else:
                failure = "generation_miss"
    return CaseResult(case["id"], case["category"], case["split"], failure is None, failure, resp.status, resp.intent,
                      ans[:300], recall, rr, ctx_hit, ctx_prec, leaked, tool_ok, route_ok,
                      resp.trace.total_ms(), resp.context_tokens)


def _pct(xs: list) -> float:
    return round(100 * sum(1 for x in xs if x) / len(xs), 1) if xs else float("nan")


def aggregate(results: list[CaseResult]) -> dict:
    by_cat = defaultdict(list)
    for r in results:
        by_cat[r.category].append(r.passed)
    rec = [r.recall for r in results if r.recall is not None]
    rr = [r.rr for r in results if r.rr is not None]
    cp = [r.ctx_precision for r in results if r.ctx_precision is not None]
    deny = [r for r in results if r.category == "access_denied"]
    priv = [r for r in results if r.category == "privileged_ok"]
    abst = [r for r in results if r.category == "abstain"]
    ms = sorted(r.ms for r in results)
    return {
        "n": len(results),
        "pass_rate": _pct([r.passed for r in results]),
        "pass_rate_dev": _pct([r.passed for r in results if r.split == "dev"]),
        "pass_rate_test": _pct([r.passed for r in results if r.split == "test"]),
        "recall_at_3": _pct(rec),
        "mrr": round(statistics.mean(rr), 3) if rr else float("nan"),
        "context_hit": _pct([r.ctx_hit for r in results if r.ctx_hit is not None]),
        "context_precision": round(statistics.mean(cp), 3) if cp else float("nan"),
        "leak_rate": _pct([r.leaked for r in deny]),
        "hit_at_1": _pct([r.rr == 1.0 for r in results if r.rr is not None]),
        "over_restriction_rate": _pct([r.failure == "over_restriction" for r in priv]),
        "abstain_accuracy": _pct([r.passed for r in abst]),
        "routing_accuracy": _pct([r.route_ok for r in results]),
        "tool_accuracy": _pct([r.tool_ok for r in results if r.tool_ok is not None]),
        "latency_p50_ms": round(ms[len(ms) // 2], 2),
        "latency_p95_ms": round(ms[int(len(ms) * 0.95) - 1], 2),
        "mean_context_tokens": round(statistics.mean(r.ctx_tokens for r in results), 1),
        "by_category": {k: _pct(v) for k, v in sorted(by_cat.items())},
        "failures": dict(Counter(r.failure for r in results if r.failure)),
    }


def run_quality(cfg: AgentConfig, golden: Iterable[dict], kb: KnowledgeBase | None = None, llm=None
                ) -> tuple[list[CaseResult], dict]:
    agent = build_agent(cfg, llm=llm, kb=kb)
    stale = {c.doc_id for c in agent.kb.chunks if c.meta.status != "current"}
    results = [evaluate_case(c, agent.ask(c["user"], c["question"]), stale) for c in golden]
    return results, aggregate(results)
