"""Deterministic local embedding (no network, no model download).

The default embedder hashes token/bigram features into a fixed-dimension,
L2-normalised vector. A small curated synonym table bridges the paraphrase gap
that pure character n-grams cannot ("胡说" -> "幻觉"), so the semantic channel
works offline and reproducibly. Production deployments can swap in BGE-M3 by
implementing the same ``embed()`` protocol and re-compiling the index (the
embedder version is part of the index fingerprint).
"""
from __future__ import annotations

import math
from hashlib import blake2b
from typing import Dict, Iterable, List, Tuple

from compiler.tokenizer import tokenize

EMBEDDER_VERSION = "hashing-char-v1"
DEFAULT_DIM = 512

# token -> paraphrases that should land in the same region of the space.
SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "胡说": ("幻觉", "编造"),
    "编造": ("幻觉", "凭空"),
    "捏造": ("幻觉", "凭空"),
    "一本正经": ("幻觉",),
    "凭空": ("幻觉",),
    "防止": ("避免",),
    "智能体": ("agent", "代理"),
    "代理": ("agent",),
    "经验": ("记忆", "skill"),
    "共用": ("共享", "共用"),
    "共享": ("共用", "share"),
    "切": ("分块", "切块"),
    "切块": ("分块",),
    "分段": ("分块",),
    "吵架": ("冲突",),
    "遗忘": ("失忆",),
    "失忆": ("遗忘",),
    "追溯": ("溯源", "引用"),
    "出处": ("溯源", "引用", "来源"),
    "检索": ("召回", "搜索"),
    "搜索": ("检索",),
    "打分": ("评分", "score"),
    "排序": ("排名", "rank"),
    "权限": ("隔离", "scope"),
    "私密": ("private",),
    "只读": ("readonly",),
    "交接": ("handoff",),
    "阶段": ("phase", "里程碑"),
    "指标": ("metric", "度量"),
    "衡量": ("度量", "指标"),
    "切分": ("分块",),
    "上下文": ("context",),
    "太长": ("分块", "上下文"),
    "塞不进": ("分块", "上下文"),
}


def _bucket(feature: str, dim: int) -> Tuple[int, float]:
    digest = blake2b(feature.encode("utf-8"), digest_size=8).digest()
    value = int.from_bytes(digest, "big")
    return value % dim, (1.0 if value & (1 << 63) else -1.0)


class HashingEmbedder:
    """Feature-hashing embedder implementing ``embed(text) -> List[float]``."""

    version = EMBEDDER_VERSION

    def __init__(
        self,
        dim: int = DEFAULT_DIM,
        synonyms: Dict[str, Tuple[str, ...]] | None = None,
        synonym_weight: float = 0.8,
    ) -> None:
        self.dim = dim
        self.synonyms = SYNONYMS if synonyms is None else synonyms
        self.synonym_weight = synonym_weight

    def _features(self, text: str) -> Iterable[Tuple[str, float]]:
        counts: Dict[str, float] = {}
        for token in tokenize(text):
            counts[token] = counts.get(token, 0.0) + 1.0
            for expansion in self.synonyms.get(token, ()):  # paraphrase bridge
                counts[expansion] = counts.get(expansion, 0.0) + self.synonym_weight
        for feature, count in counts.items():
            # sublinear term frequency keeps long documents from dominating
            yield feature, 1.0 + math.log(count)

    def embed(self, text: str) -> List[float]:
        vector = [0.0] * self.dim
        for feature, weight in self._features(text or ""):
            index, sign = _bucket(feature, self.dim)
            vector[index] += sign * weight
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0.0:
            return vector
        return [value / norm for value in vector]


def cosine(left: List[float], right: List[float]) -> float:
    """Dot product of two L2-normalised vectors."""
    return sum(a * b for a, b in zip(left, right))
