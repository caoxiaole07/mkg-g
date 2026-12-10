"""Reciprocal Rank Fusion (RRF)."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple


def rrf(
    rankings: Dict[str, List[str]],
    k: int = 60,
    weights: Optional[Dict[str, float]] = None,
) -> List[Tuple[str, float]]:
    """Fuse ranked id lists: ``score(d) = Σ w_c / (k + rank_c(d))``.

    Only channels that actually returned a document contribute, which keeps a
    missing channel from penalising a candidate.
    """
    weights = weights or {}
    scores: Dict[str, float] = {}
    for channel, ranking in rankings.items():
        weight = weights.get(channel, 1.0)
        if weight <= 0.0:
            continue
        for rank, doc_id in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + weight / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))
