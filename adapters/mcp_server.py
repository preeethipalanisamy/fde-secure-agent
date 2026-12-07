"""MCP server exposing the secured helpdesk tools.   *** NOT EXECUTED in the authoring sandbox. ***

    pip install "mcp[cli]"
    FDE_USER_ID=carol python adapters/mcp_server.py        # stdio transport, e.g. for Claude Desktop / MCP Inspector

Written against the documented FastMCP API (mcp.server.fastmcp). If your installed version differs,
adjust the import/decorators; the security logic lives in ToolRuntime and does not change.

IDENTITY: an MCP tool must never accept 'user_id' as an argument (the model could simply lie). Over stdio the
identity here comes from the process environment, set by whoever launched the server. Over HTTP you would
derive it from the validated OAuth token of the request. Same rule either way: identity is not model input.
"""
import os

from _shared import RUNTIME, user_or_raise
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("meridian-helpdesk")


def caller():
    return user_or_raise(os.environ.get("FDE_USER_ID", ""))


@mcp.tool()
def search_docs(query: str) -> str:
    """Search the IT knowledge base. Results are limited to documents the caller may read."""
    return RUNTIME.search_docs(caller(), query).display


@mcp.tool()
def get_ticket(ticket_id: str) -> str:
    """Fetch one ticket by id (e.g. TCK-1001). Inaccessible tickets look exactly like missing ones."""
    return RUNTIME.get_ticket(caller(), ticket_id).display


@mcp.tool()
def search_tickets(assignee: str = "", requester: str = "", status: str = "", department: str = "",
                   priority: str = "", title_contains: str = "") -> str:
    """Search tickets by exact filters. Results are limited to tickets the caller may read."""
    filters = {k: v for k, v in dict(assignee=assignee, requester=requester, status=status, department=department,
                                     priority=priority, title_contains=title_contains).items() if v}
    return RUNTIME.search_tickets(caller(), **filters).display


@mcp.tool()
def add_comment(ticket_id: str, text: str) -> str:
    """Request a comment on a ticket. The write is held until a human approves it out-of-band."""
    return RUNTIME.add_comment(caller(), ticket_id, text).display


if __name__ == "__main__":
    mcp.run()
