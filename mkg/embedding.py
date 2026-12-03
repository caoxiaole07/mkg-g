"""Embedding providers.

The default provider is a deterministic hashing embedder implemented with the
standard library only, so the MVP runs with no external model or network.  It
maps tokens (including CJK bigrams) into a fixed-dimension, L2-normalised
vector.  A provider interface is exposed so a real model (e.g. BGE) can be
plugged in later without touching the retrieval layer.
"""

from __future__ import annotations

import hashlib
import math
from typing import Protocol, Sequence

from .tokenize import tokenize


class Embedder(Protocol):
    dim: int

    def embed(self, text: str) -> list[float]: ...


def _hash(token: str) -> int:
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big")


class HashingEmbedder:
    """Deterministic feature-hashing embedder (zero dependency)."""

    def __init__(self, dim: int = 256):
        if dim <= 0:
            raise ValueError("dim must be positive")
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        for token in tokenize(text):
            value = _hash(token)
            index = value % self.dim
            sign = 1.0 if (value >> 63) & 1 == 0 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0:
            return vector
        return [v / norm for v in vector]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b:
        return 0.0
    if len(a) != len(b):
        raise ValueError("vector dimension mismatch")
    return sum(x * y for x, y in zip(a, b))


def get_embedder() -> Embedder:
    return HashingEmbedder()