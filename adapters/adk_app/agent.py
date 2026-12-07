"""Google Agent Development Kit (ADK) agent over the same secured tools.   *** NOT EXECUTED in the authoring sandbox. ***

    pip install google-adk
    export GOOGLE_API_KEY=...            # Gemini API key from Google AI Studio (or configure Vertex AI)
    adk web adapters                     # run from the repository root, then pick "adk_app" in the dev UI

Why this file matters: here the MODEL chooses which tool to call (true agentic tool use), unlike the plan-then-execute
design of the main agent. That is exactly the situation where prompt injection becomes dangerous, so every tool
resolves the caller from SESSION STATE (set by your login layer), never from a tool argument.

Written against the documented ADK API (google.adk.agents.Agent, ToolContext, before_agent_callback). Adjust names
if your installed version differs; the security logic lives in ToolRuntime.
"""
import os
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))   # make adapters/_shared importable

from _shared import RUNTIME, user_or_raise                     # noqa: E402
from fde_agent.llm.base import SYSTEM_PROMPT                    # noqa: E402
from google.adk.agents import Agent                             # noqa: E402
from google.adk.tools import ToolContext                        # noqa: E402


def _caller(tool_context: ToolContext):
    return user_or_raise(tool_context.state.get("user_id", ""))


def set_default_user(callback_context):
    """Demo only: pre-select a user. In production the session's user_id comes from your authentication layer."""
    if "user_id" not in callback_context.state:
        callback_context.state["user_id"] = os.environ.get("FDE_USER_ID", "alice")
    return None


def search_docs(query: str, tool_context: ToolContext) -> dict:
    """Search the IT knowledge base (only documents the signed-in user may read)."""
    return {"result": RUNTIME.search_docs(_caller(tool_context), query).display}


def get_ticket(ticket_id: str, tool_context: ToolContext) -> dict:
    """Fetch one ticket by id such as TCK-1001."""
    return {"result": RUNTIME.get_ticket(_caller(tool_context), ticket_id).display}


def search_tickets(assignee: str = "", requester: str = "", status: str = "", department: str = "",
                   priority: str = "", title_contains: str = "", tool_context: ToolContext = None) -> dict:
    """Search tickets by exact filters (only tickets the signed-in user may read)."""
    filters = {k: v for k, v in dict(assignee=assignee, requester=requester, status=status, department=department,
                                     priority=priority, title_contains=title_contains).items() if v}
    return {"result": RUNTIME.search_tickets(_caller(tool_context), **filters).display}


def add_comment(ticket_id: str, text: str, tool_context: ToolContext) -> dict:
    """Request a comment on a ticket. A human must approve it before it is written."""
    return {"result": RUNTIME.add_comment(_caller(tool_context), ticket_id, text).display}


root_agent = Agent(
    name="meridian_helpdesk",
    model=os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"),
    description="IT helpdesk assistant with permission-aware knowledge and ticket tools.",
    instruction=SYSTEM_PROMPT,
    tools=[search_docs, get_ticket, search_tickets, add_comment],
    before_agent_callback=set_default_user,
)
