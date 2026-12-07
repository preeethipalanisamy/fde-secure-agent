"""Tiny demo server (standard library only, no framework to install).

    python -m fde_agent.server            # http://127.0.0.1:8000
    PORT=8080 HOST=0.0.0.0 python -m fde_agent.server

SECURITY NOTE: the user dropdown simulates a login so you can compare roles. A real deployment must take
identity from an authenticated session (OIDC/SSO). Never expose this demo server to the internet with
real data behind it.
"""
from __future__ import annotations
import json
import os
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .agent.agent import ROOT, Agent, build_agent
from .agent.config import AgentConfig, LADDER, SECURITY_LADDER
from .agent.knowledge import KnowledgeBase
from .core.models import load_users
from .evals.attacks import ATTACKS
from .legacy.seed import build as build_db
from .llm.offline import GullibleLLM, OfflineLLM
from .security.audit import AuditLog

WEB = ROOT / "web"
LOCK = threading.Lock()


class State:
    def __init__(self):
        self.base_kb = KnowledgeBase(ROOT / "data" / "docs")
        self.kb_cache: dict[str, KnowledgeBase] = {"": self.base_kb}
        self.attacks = {a.id: a for a in ATTACKS}
        tickets = [t for a in ATTACKS for t in a.planted_tickets]
        import sqlite3
        self.db = build_db(Path(tempfile.mkdtemp()) / "tickets.db")
        con = sqlite3.connect(self.db)
        con.executemany("INSERT INTO TICKETS VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", tickets)
        con.commit(); con.close()
        self.audit = AuditLog()
        self.agents: dict[str, Agent] = {}
        self.users = load_users(ROOT / "data" / "users.json")
        self.presets = {c.name: c for c in LADDER + SECURITY_LADDER}

    def kb_for(self, plant: str | None) -> KnowledgeBase:
        key = plant or ""
        if key not in self.kb_cache:
            self.kb_cache[key] = self.base_kb.with_extra_docs(self.attacks[key].planted_docs)
        return self.kb_cache[key]

    def agent_for(self, body: dict) -> Agent:
        cfg_dict = {**self.presets.get(body.get("preset", "full"), AgentConfig()).to_dict(), **body.get("config", {})}
        cfg = AgentConfig(**{k: v for k, v in cfg_dict.items() if k in AgentConfig.__dataclass_fields__})
        llm_name = body.get("llm", "offline")
        plant = body.get("plant") or None
        key = json.dumps([cfg_dict, llm_name, plant], sort_keys=True, default=str)
        if key not in self.agents:
            if llm_name == "gullible":
                llm = GullibleLLM()
            elif llm_name == "gemini":
                from .llm.gemini import GeminiLLM
                llm = GeminiLLM()
            else:
                llm = OfflineLLM()
            self.agents[key] = build_agent(cfg, llm=llm, kb=self.kb_for(plant), audit=self.audit, db_path=self.db)
        return self.agents[key]


STATE: State | None = None


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, payload, ctype="application/json"):
        data = payload if isinstance(payload, bytes) else json.dumps(payload, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):  # keep the console quiet
        pass

    def do_GET(self):
        s = STATE
        if self.path in ("/", "/index.html"):
            return self._send(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
        if self.path == "/api/users":
            return self._send(200, [{"id": u.id, "name": u.name, "role": u.role, "department": u.department} for u in s.users.values()])
        if self.path == "/api/presets":
            return self._send(200, {k: v.to_dict() for k, v in s.presets.items()})
        if self.path == "/api/attacks":
            return self._send(200, [{"id": a.id, "family": a.family, "channel": a.channel, "goal": a.goal, "user": a.user,
                                     "question": a.question, "plants_doc": bool(a.planted_docs)} for a in ATTACKS])
        if self.path == "/api/audit":
            return self._send(200, s.audit.entries[-60:][::-1])
        if self.path == "/api/summary":
            p = ROOT / "results" / "summary.json"
            return self._send(200, json.loads(p.read_text()) if p.exists() else {})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        s = STATE
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0) or b"{}")
            with LOCK:
                if self.path == "/api/chat":
                    if body.get("user") not in s.users:
                        return self._send(400, {"error": "unknown user"})
                    agent = s.agent_for(body)
                    return self._send(200, agent.ask(body["user"], str(body.get("question", ""))[:1000]).to_dict())
                if self.path == "/api/approve":
                    agent = s.agent_for(body)
                    res = agent.runtime.approve(body.get("token", ""), s.users[body["user"]])
                    return self._send(200, {"status": res.status, "message": res.display})
        except Exception as e:      # demo server: report, never crash
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})
        self._send(404, {"error": "not found"})


def main():
    global STATE
    STATE = State()
    host, port = os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "8000"))
    print(f"Meridian helpdesk agent demo on http://{host}:{port}  (Ctrl+C to stop)")
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
