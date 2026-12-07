"""CI gate: regenerate the evals and FAIL THE BUILD if a protected metric regresses.

    python -m fde_agent.evals.gate

Thresholds live in thresholds.json. Lower a threshold only with a written reason in the pull request.
This is the "stop regressions before the customer sees them" step of a real deployment.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

from . import run_evals

THRESHOLDS = Path(__file__).with_name("thresholds.json")


def lookup(summary: dict, dotted: str):
    cur = summary
    for part in dotted.split("."):
        cur = cur[part]
    return cur


def check(summary: dict, thresholds: dict) -> list[str]:
    problems = []
    for key, rule in thresholds.items():
        value = lookup(summary, key)
        if "min" in rule and value < rule["min"]:
            problems.append(f"{key} = {value} is below the minimum {rule['min']}")
        if "max" in rule and value > rule["max"]:
            problems.append(f"{key} = {value} is above the maximum {rule['max']}")
    return problems


def main() -> int:
    summary = run_evals.main()
    thresholds = json.loads(THRESHOLDS.read_text())
    problems = check(summary, thresholds)
    for key, rule in thresholds.items():
        print(f"  {'FAIL' if any(p.startswith(key) for p in problems) else 'ok  '} {key} = {lookup(summary, key)}  (rule {rule})")
    if problems:
        print("\nGATE FAILED:\n - " + "\n - ".join(problems))
        return 1
    print("\nGATE PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
