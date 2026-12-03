"""Tokenisation shared by BM25 and the embedder.

ASCII runs stay whole (error codes, symbols, versions); CJK runs emit bigrams
so that Chinese text is searchable without a segmenter.
"""
from __future__ import annotations

import re
import unicodedata
from typing import List

ASCII_RE = re.compile(r"[a-z0-9]+(?:[._@/\-][a-z0-9]+)*")
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")

STOPWORDS = {
    "的", "了", "是", "在", "和", "与", "及", "而", "也", "都", "就", "这", "那",
    "the", "a", "an", "of", "to", "and", "or", "is", "are", "for", "in", "on", "with",
}


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).lower()


def tokenize(text: str) -> List[str]:
    if not text:
        return []
    normalized = normalize(text)
    tokens: List[str] = []
    for match in ASCII_RE.finditer(normalized):
        token = match.group(0)
        if token not in STOPWORDS:
            tokens.append(token)
    for match in CJK_RE.finditer(normalized):
        run = match.group(0)
        if len(run) == 1:
            if run not in STOPWORDS:
                tokens.append(run)
            continue
        for idx in range(len(run) - 1):
            tokens.append(run[idx : idx + 2])
    return tokens


GENERIC_QUERY_TERMS = {"如何", "怎么", "什么", "哪些", "多少", "是否", "时候", "需要", "可以"}


def query_terms(text: str) -> List[str]:
    """Terms that are meaningful enough to justify quoting as evidence."""
    terms: List[str] = []
    for token in tokenize(text):
        if token in GENERIC_QUERY_TERMS:
            continue
        if len(token) > 1 or token.isdigit():
            terms.append(token)
    return terms
