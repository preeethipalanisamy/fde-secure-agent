# Adapters (reference integrations, not run in the authoring sandbox)

| file | what it is | how to run |
|---|---|---|
| `adk_app/agent.py` | Google ADK agent where the *model* picks tools | `pip install google-adk` then `adk web adapters` |
| `mcp_server.py` | MCP server exposing the same four tools | `pip install "mcp[cli]"` then `FDE_USER_ID=carol python adapters/mcp_server.py` |

Both reuse `ToolRuntime`, so permissions, redaction, audit and write-approval are identical to the main agent.
The sandbox that built this repository had no network, so these two files were written against the documented APIs
but never executed. If a library version has renamed something, the fix is local to these files.
