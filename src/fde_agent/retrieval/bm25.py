"""BM25 keyword retrieval, written from scratch so you can read it.

Score(q, d) = sum over query terms t of  idf(t) * tf * (k1+1) / (tf + k1 * (1 - b + b * |d|/avgdl))
Strength: exact identifiers (ERR-4012, vpn-gw-02). Weakness: no understanding of synonyms.
"""
from __future__ import annotations
import math
from collections import Counter

from ..core.text import tokenize


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tokens = [tokenize(d) for d in docs]
        self.n = len(docs)
        self.lens = [len(t) for t in self.tokens]
        self.avgdl = sum(self.lens) / max(1, self.n)
        self.tf = [Counter(t) for t in self.tokens]
        df: Counter = Counter()
        for t in self.tokens:
            df.update(set(t))
        self.idf = {term: math.log(1 + (self.n - d + 0.5) / (d + 0.5)) for term, d in df.items()}

    def score(self, query: str, allowed: set[int] | None = None) -> list[tuple[int, float]]:
        q = tokenize(query)
        out = []
        for i in (allowed if allowed is not None else range(self.n)):
            s, tf = 0.0, self.tf[i]
            for t in q:
                f = tf.get(t, 0)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.lens[i] / self.avgdl))
            if s > 0:
                out.append((i, s))
        out.sort(key=lambda x: -x[1])
        return out
