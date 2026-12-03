"""Okapi BM25 over compiled chunks (lexical channel)."""
from __future__ import annotations

import math
from typing import Dict, Iterable, List, Tuple

from compiler.tokenizer import tokenize


class BM25Index:
    def __init__(
        self,
        chunks: Iterable[Dict[str, object]],
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.k1 = k1
        self.b = b
        self.term_freqs: Dict[str, Dict[str, int]] = {}
        self.lengths: Dict[str, int] = {}
        doc_freq: Dict[str, int] = {}
        for chunk in chunks:
            chunk_id = str(chunk["id"])
            tokens = tokenize(str(chunk.get("text", "")))
            counts: Dict[str, int] = {}
            for token in tokens:
                counts[token] = counts.get(token, 0) + 1
            self.term_freqs[chunk_id] = counts
            self.lengths[chunk_id] = max(len(tokens), 1)
            for token in counts:
                doc_freq[token] = doc_freq.get(token, 0) + 1
        total = len(self.term_freqs)
        self.avgdl = (sum(self.lengths.values()) / total) if total else 0.0
        self.idf = {
            term: math.log(1.0 + (total - freq + 0.5) / (freq + 0.5))
            for term, freq in doc_freq.items()
        }

    def search(self, query: str, limit: int = 20) -> List[Tuple[str, float]]:
        tokens = list(dict.fromkeys(tokenize(query)))
        if not tokens or not self.term_freqs:
            return []
        scores: Dict[str, float] = {}
        for chunk_id, freqs in self.term_freqs.items():
            length = self.lengths[chunk_id]
            score = 0.0
            for token in tokens:
                tf = freqs.get(token, 0)
                if not tf:
                    continue
                denom = tf + self.k1 * (1.0 - self.b + self.b * length / (self.avgdl or 1.0))
                score += self.idf.get(token, 0.0) * tf * (self.k1 + 1.0) / denom
            if score > 0.0:
                scores[chunk_id] = score
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        return ranked[:limit]
