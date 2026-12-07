"""Reranking: a second, more careful scoring pass over the few candidates retrieval returned.

Retrieval must be fast over everything, so it uses cheap scores. A reranker looks at (query, chunk) pairs
together and can afford richer features. The offline reranker below is a transparent feature-based scorer;
CrossEncoderReranker is the real-model drop-in.
Returned score is roughly 0..1 and doubles as the 'support score' used to decide whether to abstain.
"""
from __future__ import annotations

from ..core.models import Chunk
from ..core.text import tokenize, identifiers


class LexicalReranker:
    def __init__(self, idf: dict[str, float]):
        self.idf = idf

    def score(self, query: str, chunk: Chunk) -> float:
        q = set(tokenize(query))
        if not q:
            return 0.0
        c = set(tokenize(chunk.index_text))
        w = lambda toks: sum(self.idf.get(t, 1.0) for t in toks)
        coverage = w(q & c) / (w(q) or 1.0)
        qb = _bigrams(tokenize(query)); cb = _bigrams(tokenize(chunk.index_text))
        bigram = len(qb & cb) / (len(qb) or 1)
        head = set(tokenize(chunk.title + " " + chunk.heading))
        head_overlap = len(q & head) / len(q)
        ids = identifiers(query)
        id_bonus = 0.0
        if ids:
            text = chunk.index_text.lower()
            id_bonus = 0.35 * (sum(1 for i in ids if i in text) / len(ids))
        return round(min(1.3, 0.6 * coverage + 0.2 * bigram + 0.15 * head_overlap + id_bonus), 4)

    def rerank(self, query: str, chunks: list[Chunk]) -> list[tuple[Chunk, float]]:
        scored = [(c, self.score(query, c)) for c in chunks]
        scored.sort(key=lambda x: -x[1])
        return scored


def _bigrams(toks: list[str]) -> set:
    return {(toks[i], toks[i + 1]) for i in range(len(toks) - 1)}


class CrossEncoderReranker:
    """Optional: pip install sentence-transformers. Cross-encoder scores are logits; we squash to 0..1."""
    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"):
        from sentence_transformers import CrossEncoder  # lazy import
        self.model = CrossEncoder(model_name)

    def rerank(self, query: str, chunks: list[Chunk]) -> list[tuple[Chunk, float]]:
        import math
        raw = self.model.predict([(query, c.index_text) for c in chunks])
        scored = [(c, 1 / (1 + math.exp(-float(s)))) for c, s in zip(chunks, raw)]
        scored.sort(key=lambda x: -x[1])
        return scored
