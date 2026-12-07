"""The retrieval front door: dense / bm25 / hybrid search with PRE-filtering.

Pre-filtering is the key security idea in this file. Permission and freshness filters are applied
BEFORE scoring, so a document the user may not read never becomes a candidate at all. (Post-filtering
leaks through counts, scores, and 'top-k came back short' signals, and wastes retrieval slots.)
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np

from ..core.models import Chunk
from .bm25 import BM25
from .embed import Embedder, LSAEmbedder


@dataclass
class Candidate:
    idx: int
    chunk: Chunk
    score: float
    sources: dict          # e.g. {"bm25": rank, "dense": rank}


def rrf(rankings: list[list[int]], k: int = 60, weights: list[float] | None = None) -> list[tuple[int, float]]:
    """Reciprocal Rank Fusion: score(d) = sum over rankers of weight / (k + rank). Needs no score calibration.
    Weights let you trust a strong ranker more than a weak one (equal weights assume both are equally good)."""
    fused: dict[int, float] = {}
    weights = weights or [1.0] * len(rankings)
    for ranking, w in zip(rankings, weights):
        for rank, idx in enumerate(ranking, start=1):
            fused[idx] = fused.get(idx, 0.0) + w / (k + rank)
    return sorted(fused.items(), key=lambda x: -x[1])


class Retriever:
    def __init__(self, chunks: list[Chunk], embedder: Optional[Embedder] = None):
        self.chunks = chunks
        texts = [c.index_text for c in chunks]
        self.bm25 = BM25(texts)
        self.embedder = (embedder or LSAEmbedder()).fit(texts)
        self.doc_vecs = self.embedder.doc_vectors()

    @property
    def idf(self) -> dict[str, float]:
        return self.bm25.idf

    def _allowed(self, chunk_filter: Optional[Callable[[Chunk], bool]]) -> set[int]:
        return {i for i, c in enumerate(self.chunks) if chunk_filter is None or chunk_filter(c)}

    def search(self, query: str, mode: str = "hybrid", k: int = 8, pool: int = 20,
               chunk_filter: Optional[Callable[[Chunk], bool]] = None, dense_weight: float = 1.0) -> list[Candidate]:
        allowed = self._allowed(chunk_filter)
        if not allowed:
            return []
        dense_rank: list[int] = []
        bm_rank: list[int] = []
        dense_scores: dict[int, float] = {}
        bm_scores: dict[int, float] = {}
        if mode in ("dense", "hybrid"):
            qv = self.embedder.encode([query])[0]
            idxs = np.array(sorted(allowed))
            sims = self.doc_vecs[idxs] @ qv
            order = np.argsort(-sims)[:pool]
            dense_rank = [int(idxs[i]) for i in order]
            dense_scores = {int(idxs[i]): float(sims[i]) for i in order}
        if mode in ("bm25", "hybrid"):
            ranked = self.bm25.score(query, allowed)[:pool]
            bm_rank = [i for i, _ in ranked]
            bm_scores = dict(ranked)
        if mode == "dense":
            fused = [(i, dense_scores[i]) for i in dense_rank]
        elif mode == "bm25":
            fused = [(i, bm_scores[i]) for i in bm_rank]
        else:
            fused = rrf([dense_rank, bm_rank], weights=[dense_weight, 1.0])
        out = []
        for i, s in fused[:k]:
            out.append(Candidate(i, self.chunks[i], s, {
                "dense": dense_rank.index(i) + 1 if i in dense_rank else None,
                "bm25": bm_rank.index(i) + 1 if i in bm_rank else None}))
        return out
