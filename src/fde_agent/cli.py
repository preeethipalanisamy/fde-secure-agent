"""Interactive command-line chat.

    python -m fde_agent.cli --user alice
    python -m fde_agent.cli --user grace --preset no_defences --llm gullible --trace
"""
from __future__ import annotations
import argparse

from .agent.agent import build_agent
from .agent.config import AgentConfig, LADDER, SECURITY_LADDER
from .llm.offline import GullibleLLM, OfflineLLM


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--user", default="alice")
    p.add_argument("--preset", default="full", help="any name from agent/config.py (e.g. full, no_defences, full_defences)")
    p.add_argument("--llm", choices=["offline", "gullible", "gemini"], default="offline")
    p.add_argument("--trace", action="store_true", help="print the stage-by-stage trace")
    a = p.parse_args()
    presets = {c.name: c for c in LADDER + SECURITY_LADDER}
    cfg = presets.get(a.preset, AgentConfig())
    if a.llm == "gemini":
        from .llm.gemini import GeminiLLM
        llm = GeminiLLM()
    else:
        llm = GullibleLLM() if a.llm == "gullible" else OfflineLLM()
    agent = build_agent(cfg, llm=llm)
    user = agent.users[a.user]
    print(f"[{user.name} / {user.role} / {user.department}]  preset={cfg.name}  model={llm.name}\nType a question (empty line to quit).")
    while True:
        q = input("\n> ").strip()
        if not q:
            break
        r = agent.ask(a.user, q)
        print(f"\n[{r.status} | intent={r.intent} | {r.trace.total_ms()} ms]\n{r.answer}")
        if r.pending_tokens:
            if input(f"Approve pending write {r.pending_tokens[0]}? [y/N] ").lower() == "y":
                print(agent.runtime.approve(r.pending_tokens[0], user).display)
        if a.trace:
            for e in r.trace.events:
                print("   ·", e["stage"], f"{e['ms']} ms", {k: v for k, v in e.items() if k not in ("stage", "ms")})


if __name__ == "__main__":
    main()
