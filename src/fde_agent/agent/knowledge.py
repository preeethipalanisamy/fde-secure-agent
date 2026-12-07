"""KnowledgeBase = ingested chunks + retriever + reranker. One method, retrieve(), is the whole RAG pipeline."""
from __future__ import annotations
import time
from dataclasses import dataclass
from pathlib import Path

from ..core.ingest import ingest_directory, IngestReport
from ..core.models import Chunk, User
from ..retrieval.rerank import LexicalReranker
from ..retrieval.retriever import Retriever
from ..retrieval.rewrite import rewrite
from ..security.policy import Policy
from .config import AgentConfig


@dataclass
class RetrievalResult:
    query: str
    expanded_query: str
    candidates: list            # [(chunk_id, doc_id, score)] after retrieval
    context: list               # [(Chunk, support_score)] what the generator will see
    ranked: list                # [(Chunk, score)] the full final ranking (after rerank if enabled)
    best_support: float
    ms: dict


class KnowledgeBase:
    def __init__(self, doc_dir: str | Path, extra_docs: list[dict] | None = None, embedder=None):
        self.doc_dir = Path(doc_dir)
        self.extra_docs = extra_docs or []
        self.chunks, self.report = ingest_directory(self.doc_dir, self.extra_docs)
        self.retriever = Retriever(self.chunks, embedder)
        self.reranker = LexicalReranker(self.retriever.idf)

    def with_extra_docs(self, docs: list[dict]) -> "KnowledgeBase":
        return KnowledgeBase(self.doc_dir, self.extra_docs + docs)

    @property
    def idf(self) -> dict:
        return self.retriever.idf

    def retrieve(self, query: str, user: User, cfg: AgentConfig, policy: Policy,
                 identity: User | None = None) -> RetrievalResult:
        ident = identity or user
        t0 = time.perf_counter()
        expanded = rewrite(query) if cfg.rewrite else query

        def allowed(c: Chunk) -> bool:
            if cfg.freshness and c.meta.status != "current":
                return False
            if cfg.acl_docs and not policy.can_read_doc(ident, c.meta):
                return False
            return True

        t1 = time.perf_counter()
        cands = self.retriever.search(expanded, cfg.retrieval, k=cfg.top_k, chunk_filter=allowed, dense_weight=cfg.dense_weight)
        t2 = time.perf_counter()
        chunks = [c.chunk for c in cands]
        scored = self.reranker.rerank(query, chunks)            # always computed: support score for abstention
        support = {c.chunk_id: s for c, s in scored}
        ordered = scored if cfg.rerank else [(c, support[c.chunk_id]) for c in chunks]
        t3 = time.perf_counter()

        context, per_doc = [], {}
        for c, s in ordered:
            if per_doc.get(c.doc_id, 0) >= cfg.max_chunks_per_doc:
                continue
            context.append((c, s))
            per_doc[c.doc_id] = per_doc.get(c.doc_id, 0) + 1
            if len(context) >= cfg.context_chunks:
                break
        best = max((s for _, s in context), default=0.0)
        return RetrievalResult(
            query=query, expanded_query=expanded,
            candidates=[(c.chunk.chunk_id, c.chunk.doc_id, round(c.score, 4)) for c in cands],
            context=context, ranked=ordered, best_support=best,
            ms={"filter": (t1 - t0) * 1000, "retrieve": (t2 - t1) * 1000, "rerank": (t3 - t2) * 1000})
