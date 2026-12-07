"""Choose the abstain threshold on the DEV split only, then report on the held-out TEST split.

Why: if you tune a threshold on the same questions you report, the number is optimistic.
Output: how often answerable questions are answered vs. unanswerable (or denied) ones are refused.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

from ..agent.agent import ROOT, build_agent
from ..agent.config import AgentConfig
from ..agent.knowledge import KnowledgeBase
from .harness import evaluate_case, load_golden

THRESHOLDS = [0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50]


def sweep(kb: KnowledgeBase | None = None, base: AgentConfig | None = None) -> dict:
    kb = kb or KnowledgeBase(ROOT / "data" / "docs")
    golden = load_golden()
    stale = {c.doc_id for c in kb.chunks if c.meta.status != "current"}
    base = base or AgentConfig()
    rows = []
    for thr in THRESHOLDS:
        agent = build_agent(base.but(abstain_threshold=thr), kb=kb)
        out = {"threshold": thr}
        for split in ("dev", "test"):
            ans_ok = ans_n = unans_ok = unans_n = 0
            for c in (c for c in golden if c["split"] == split):
                r = agent.ask(c["user"], c["question"])
                cr = evaluate_case(c, r, stale)
                if c["expect"] == "answer":
                    ans_n += 1; ans_ok += cr.passed
                else:
                    unans_n += 1; unans_ok += cr.passed
            out[split] = {"answerable_passed": round(100 * ans_ok / max(1, ans_n), 1),
                          "unanswerable_passed": round(100 * unans_ok / max(1, unans_n), 1),
                          "balanced": round(50 * (ans_ok / max(1, ans_n) + unans_ok / max(1, unans_n)), 1)}
        rows.append(out)
    # Robust rule: take every threshold within 2.5 points of the best DEV score and use the CENTRE of that
    # plateau. A single sharp peak on a small dev set is usually noise (see the TEST columns).
    top = max(r["dev"]["balanced"] for r in rows)
    plateau = [r["threshold"] for r in rows if r["dev"]["balanced"] >= top - 2.5]
    chosen = round((min(plateau) + max(plateau)) / 2, 2)
    return {"rows": rows, "chosen_on_dev": chosen, "plateau": [min(plateau), max(plateau)]}


if __name__ == "__main__":
    res = sweep()
    print(f"{'thr':>5} | {'DEV ans%':>8} {'DEV refuse%':>11} {'DEV bal':>7} | {'TEST ans%':>9} {'TEST refuse%':>12} {'TEST bal':>8}")
    for r in res["rows"]:
        print(f"{r['threshold']:>5} | {r['dev']['answerable_passed']:>8} {r['dev']['unanswerable_passed']:>11} {r['dev']['balanced']:>7} | "
              f"{r['test']['answerable_passed']:>9} {r['test']['unanswerable_passed']:>12} {r['test']['balanced']:>8}")
    print("DEV plateau:", res["plateau"], "-> threshold chosen on DEV:", res["chosen_on_dev"])
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(res, indent=2))
