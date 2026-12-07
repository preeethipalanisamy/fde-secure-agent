from __future__ import annotations
import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class User:
    id: str
    name: str
    role: str
    department: str
    manages: tuple = ()


def load_users(path: str | Path) -> dict[str, User]:
    raw = json.loads(Path(path).read_text())
    return {uid: User(id=uid, name=v["name"], role=v["role"], department=v["department"],
                      manages=tuple(v.get("manages", []))) for uid, v in raw.items()}


@dataclass(frozen=True)
class DocMeta:
    doc_id: str
    title: str
    version: str
    status: str            # current | deprecated
    classification: str    # public | internal | confidential | restricted
    owner_dept: str
    updated: str


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    heading: str
    text: str                 # the clean body text of this chunk
    meta: DocMeta
    index_text: str = ""      # "Title > Heading: text"  (contextual header used for BM25 + embeddings)

    def citation(self) -> str:
        return f"{self.doc_id} §{self.heading}" if self.heading else self.doc_id


@dataclass
class Trace:
    """Everything the agent did, stage by stage. The eval harness reads this to attribute failures."""
    events: list = field(default_factory=list)

    def add(self, stage: str, ms: float = 0.0, **data):
        self.events.append({"stage": stage, "ms": round(ms, 3), **data})

    def get(self, stage: str):
        for e in self.events:
            if e["stage"] == stage:
                return e
        return None

    def total_ms(self) -> float:
        return round(sum(e["ms"] for e in self.events), 3)
