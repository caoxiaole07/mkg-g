"""Small, dependency-free BM25 index."""

from __future__ import annotations

import math
from collections import Counter

from .tokenize import tokenize


class BM25Index:
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self._docs: dict[str, Counter] = {}
        self._lengths: dict[str, int] = {}
        self._df: Counter = Counter()
        self._avg_len = 0.0

    def add(self, doc_id: str, text: str) -> None:
        tokens = tokenize(text)
        counts = Counter(tokens)
        if doc_id in self._docs:
            self._remove(doc_id)
        self._docs[doc_id] = counts
        self._lengths[doc_id] = max(len(tokens), 1)
        for term in counts:
            self._df[term] += 1
        self._recompute()

    def _remove(self, doc_id: str) -> None:
        old = self._docs.pop(doc_id)
        self._lengths.pop(doc_id, None)
        for term in old:
            self._df[term] -= 1
            if self._df[term] <= 0:
                del self._df[term]

    def _recompute(self) -> None:
        self._avg_len = (sum(self._lengths.values()) / len(self._lengths)
                         if self._lengths else 0.0)

    def __len__(self) -> int:
        return len(self._docs)

    def search(self, query: str, k: int = 10) -> list[tuple[str, float]]:
        terms = tokenize(query)
        if not terms or not self._docs:
            return []
        n = len(self._docs)
        scores: dict[str, float] = {}
        for doc_id, counts in self._docs.items():
            length = self._lengths[doc_id]
            score = 0.0
            for term in terms:
                freq = counts.get(term, 0)
                if not freq:
                    continue
                df = self._df.get(term, 0)
                idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
                denom = freq + self.k1 * (1 - self.b + self.b * length / (self._avg_len or 1))
                score += idf * freq * (self.k1 + 1) / denom
            if score > 0:
                scores[doc_id] = score
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        return ranked[:k]