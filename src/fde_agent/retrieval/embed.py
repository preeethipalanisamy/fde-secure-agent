"""Dense embeddings behind one small interface.

LSAEmbedder (default) needs only numpy: TF-IDF followed by truncated SVD ("latent semantic analysis").
It captures co-occurrence ("lockout" appears near "failed" and "attempts") but knows nothing about
the wider world. Swap in SentenceTransformerEmbedder for real semantic embeddings; nothing else changes.
"""
from __future__ import annotations
import math
from collections import Counter
from typing import Protocol

import numpy as np

from ..core.text import tokenize


class Embedder(Protocol):
    def fit(self, texts: list[str]) -> "Embedder": ...
    def encode(self, texts: list[str]) -> np.ndarray: ...


class LSAEmbedder:
    def __init__(self, dim: int = 48):
        self.dim = dim

    def fit(self, texts: list[str]) -> "LSAEmbedder":
        toks = [tokenize(t) for t in texts]
        df: Counter = Counter()
        for t in toks:
            df.update(set(t))
        self.vocab = {w: i for i, w in enumerate(sorted(df))}
        n = len(texts)
        self.idf = np.array([math.log((n + 1) / (df[w] + 1)) + 1 for w in sorted(df)])
        X = np.vstack([self._tfidf(t) for t in toks])
        k = max(2, min(self.dim, min(X.shape) - 1))
        U, S, Vt = np.linalg.svd(X, full_matrices=False)
        self.proj = Vt[:k].T                # vocab x k
        self._doc = self._norm(U[:, :k] * S[:k])
        return self

    def _tfidf(self, tokens: list[str]) -> np.ndarray:
        v = np.zeros(len(self.vocab))
        for w, c in Counter(tokens).items():
            if w in self.vocab:
                v[self.vocab[w]] = (1 + math.log(c)) * self.idf[self.vocab[w]]
        n = np.linalg.norm(v)
        return v / n if n else v

    @staticmethod
    def _norm(M: np.ndarray) -> np.ndarray:
        n = np.linalg.norm(M, axis=1, keepdims=True)
        n[n == 0] = 1
        return M / n

    def doc_vectors(self) -> np.ndarray:
        return self._doc

    def encode(self, texts: list[str]) -> np.ndarray:
        return self._norm(np.vstack([self._tfidf(tokenize(t)) @ self.proj for t in texts]))


class SentenceTransformerEmbedder:
    """Optional real embeddings: pip install sentence-transformers. Not exercised in offline CI."""
    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2"):
        self.model_name = model_name

    def fit(self, texts: list[str]):
        from sentence_transformers import SentenceTransformer  # lazy import
        self.model = SentenceTransformer(self.model_name)
        self._doc = self.model.encode(texts, normalize_embeddings=True)
        return self

    def doc_vectors(self) -> np.ndarray:
        return self._doc

    def encode(self, texts: list[str]) -> np.ndarray:
        return self.model.encode(texts, normalize_embeddings=True)
