"""Shared bootstrap for the ADK and MCP adapters: build ONE secured ToolRuntime and reuse it.

Both adapters expose the same four tools. The security logic is NOT re-implemented here: every call goes through
fde_agent.agent.tools.ToolRuntime, so permissions, audit and approvals behave identically to the main agent.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fde_agent.agent.agent import build_agent          # noqa: E402
from fde_agent.agent.config import AgentConfig         # noqa: E402

AGENT = build_agent(AgentConfig())                      # full defences
RUNTIME, USERS = AGENT.runtime, AGENT.users


def user_or_raise(user_id: str):
    if user_id not in USERS:
        raise PermissionError("unknown user")
    return USERS[user_id]
