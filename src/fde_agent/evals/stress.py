"""Retrieval stress test: does the retrieval design still hold up when the corpus gets 10x bigger?

With ~60 chunks almost any retriever looks perfect. This script adds confusable DISTRACTOR documents
(same vocabulary, similar error codes, different facts) and re-measures ranking quality for each
retrieval configuration. It measures retrieval only (no generation), so it is fast and deterministic.
"""
from __future__ import annotations
import json
import random
import statistics
import sys
from pathlib import Path

from ..agent.agent import ROOT
from ..agent.config import AgentConfig
from ..agent.knowledge import KnowledgeBase
from ..core.models import load_users
from ..security.policy import Policy
from .harness import load_golden

TOPICS = ["mailbox quota", "password rotation", "laptop refresh", "backup retention", "vpn access", "wifi access",
          "printer usage", "access recertification", "change approval", "incident escalation", "software licence",
          "device wipe", "mfa enrolment", "cloud tagging", "database access", "on-call handover", "remote stipend"]
GROUPS = ["contractors", "vendors", "trainees", "executives", "the finance team", "the legal team", "night-shift staff",
          "regional offices", "visiting auditors", "the research lab"]
CAUSES = ["the licence server timed out", "the profile is corrupted", "the proxy rejected the request",
          "the token signature is invalid", "the disk quota was exceeded", "the session was revoked"]
UNITS = ["days", "GB", "minutes", "hours", "attempts", "business days"]
RESERVED = {4012, 4015, 4020}


def make_distractors(n: int, seed: int = 13) -> list[dict]:
    rnd = random.Random(seed)
    docs = []
    for i in range(n):
        topic, group = rnd.choice(TOPICS), rnd.choice(GROUPS)
        code = rnd.choice([c for c in range(4000, 4100) if c not in RESERVED])
        s1 = f"The {topic} limit for {group} is {rnd.randint(2, 99)} {rnd.choice(UNITS)}."
        s2 = f"Error ERR-{code} means {rnd.choice(CAUSES)}."
        s3 = f"Requests about {topic} for {group} go to the {rnd.choice(['helpdesk', 'platform team', 'security team'])}."
        docs.append({"doc_id": f"DX-{i:04d}", "file": "-", "title": f"{group.title()} {topic.title()} Notes",
                     "version": "1", "status": "current", "classification": "internal", "owner_dept": "IT-Support",
                     "updated": "2026-01-01", "text": f"# {group.title()} {topic.title()} Notes\n\n## Rules\n- {s1}\n- {s2}\n- {s3}\n"})
    return docs


CONFIGS = [
    ("dense only",            dict(retrieval="dense", rerank=False, rewrite=False)),
    ("bm25 only",             dict(retrieval="bm25", rerank=False, rewrite=False)),
    ("hybrid (RRF)",          dict(retrieval="hybrid", rerank=False, rewrite=False)),
    ("hybrid, dense weight 0.3", dict(retrieval="hybrid", rerank=False, rewrite=False, dense_weight=0.3)),
    ("hybrid + rerank",       dict(retrieval="hybrid", rerank=True, rewrite=False)),
    ("hybrid(0.3) + rerank",  dict(retrieval="hybrid", rerank=True, rewrite=False, dense_weight=0.3)),
    ("hybrid(0.3) + rerank + rewrite", dict(retrieval="hybrid", rerank=True, rewrite=True, dense_weight=0.3)),
]


def run(sizes=(0, 150, 600)) -> dict:
    golden = [c for c in load_golden() if c["expected_docs"] and c["expect"] == "answer" and c["intent"] == "doc_question"]
    users, policy = load_users(ROOT / "data" / "users.json"), Policy()
    out = {"n_queries": len(golden), "sizes": {}}
    for n in sizes:
        kb = KnowledgeBase(ROOT / "data" / "docs", extra_docs=make_distractors(n))
        rows = {}
        for label, kw in CONFIGS:
            cfg = AgentConfig(**kw)
            hits1, rec3, rrs = [], [], []
            for c in golden:
                res = kb.retrieve(c["question"], users[c["user"]], cfg, policy)
                ranked = list(dict.fromkeys(ch.doc_id for ch, _ in res.ranked))
                exp = set(c["expected_docs"])
                ranks = [i + 1 for i, d in enumerate(ranked) if d in exp]
                rr = 1 / ranks[0] if ranks else 0.0
                hits1.append(rr == 1.0); rec3.append(bool(ranks and ranks[0] <= 3)); rrs.append(rr)
            rows[label] = {"hit@1": round(100 * sum(hits1) / len(hits1), 1), "recall@3": round(100 * sum(rec3) / len(rec3), 1),
                           "mrr": round(statistics.mean(rrs), 3)}
        out["sizes"][f"{n} distractors ({len(kb.chunks)} chunks)"] = rows
    return out


if __name__ == "__main__":
    res = run()
    for size, rows in res["sizes"].items():
        print(f"\n== {size}   ({res['n_queries']} queries)")
        for label, m in rows.items():
            print(f"  {label:28} hit@1={m['hit@1']:5}  recall@3={m['recall@3']:5}  MRR={m['mrr']}")
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(res, indent=2))
