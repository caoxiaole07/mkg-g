"""Tokenisation for Chinese/English mixed text (BM25 + hashing embeddings)."""

from __future__ import annotations

import re

_WORD = re.compile(r"[A-Za-z0-9_]+")
_CJK = re.compile(r"[\u4e00-\u9fff]")
_PUNCT = re.compile(r"[^\w\u4e00-\u9fff]+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    """Return lowercase word tokens plus CJK unigrams and bigrams."""
    if not text:
        return []
    tokens: list[str] = [m.group(0).lower() for m in _WORD.finditer(text)]
    cjk_chars = [ch for ch in text if _CJK.match(ch)]
    tokens.extend(cjk_chars)
    for first, second in zip(cjk_chars, cjk_chars[1:]):
        tokens.append(first + second)
    if not tokens:
        tokens = [t.lower() for t in _PUNCT.split(text) if t]
    return tokens


def normalize(text: str) -> str:
    return " ".join(tokenize(text))