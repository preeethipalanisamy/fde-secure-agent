"""Append-only audit log. FDEs get asked 'who accessed what, and why was it denied?' on day one."""
from __future__ import annotations
import json
import time
from pathlib import Path


class AuditLog:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else None
        self.entries: list[dict] = []

    def record(self, **fields) -> dict:
        entry = {"ts": round(time.time(), 3), **fields}
        self.entries.append(entry)
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def where(self, **match) -> list[dict]:
        return [e for e in self.entries if all(e.get(k) == v for k, v in match.items())]
