"""Lightweight reranker standing in for a cross-encoder.

It re-scores candidates with query coverage, exact-phrase evidence and the
dense-channel similarity. The interface is intentionally small so a real
cross-encoder can replace it without touching the retrieval pipeline.
"""
from __future__ import annotations

from typing import Dict, Iterable, List

from compiler.tokenizer import normalize, query_terms, tokenize


class HeuristicReranker:
    def __init__(self, phrase_bonus: float = 0.25, coverage_weight: float = 0.6) -> None:
        self.phrase_bonus = phrase_bonus
        self.coverage_weight = coverage_weight

    def score(self, query: str, text: str, rrf_score: float, vector_score: float, max_rrf: float) -> float:
        terms = set(query_terms(query)) or set(tokenize(query))
        chunk_tokens = set(tokenize(text))
        coverage = (len(terms & chunk_tokens) / len(terms)) if terms else 0.0
        phrase = 1.0 if normalize(query).strip() and normalize(query).strip() in normalize(text) else 0.0
        norm_rrf = (rrf_score / max_rrf) if max_rrf else 0.0
        signal = (
            self.coverage_weight * coverage
            + self.phrase_bonus * phrase
            + (1.0 - self.coverage_weight - self.phrase_bonus) * max(min(vector_score, 1.0), 0.0)
        )
        return 0.6 * norm_rrf + 0.4 * signal

    def rerank(
        self,
        query: str,
        candidates: Iterable[Dict[str, object]],
        top_k: int = 5,
    ) -> List[Dict[str, object]]:
        candidates = list(candidates)
        if not candidates:
            return []
        max_rrf = max(float(candidate.get("rrf", 0.0)) for candidate in candidates) or 1.0
        rescored = []
        for candidate in candidates:
            final = self.score(
                query,
                str(candidate.get("text", "")),
                float(candidate.get("rrf", 0.0)),
                float(candidate.get("vector", 0.0)),
                max_rrf,
            )
            enriched = dict(candidate)
            enriched["final"] = final
            rescored.append(enriched)
        rescored.sort(key=lambda item: (-float(item["final"]), str(item["chunk_id"])))
        return rescored[:top_k]
