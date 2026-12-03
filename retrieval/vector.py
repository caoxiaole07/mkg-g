"""Cosine-similarity search over pre-normalised embeddings (dense channel)."""
from __future__ import annotations

import math
from typing import Dict, List, Tuple


class VectorIndex:
    def __init__(self, vectors: Dict[str, List[float]]) -> None:
        self.vectors = vectors

    def search(self, query_vector: List[float], limit: int = 20) -> List[Tuple[str, float]]:
        if not query_vector or not self.vectors:
            return []
        scores: Dict[str, float] = {}
        for chunk_id, vector in self.vectors.items():
            score = sum(a * b for a, b in zip(query_vector, vector))
            if score > 0.0:
                scores[chunk_id] = score
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        return ranked[:limit]
