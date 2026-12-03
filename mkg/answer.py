"""Extractive answer construction with mandatory citations."""

from __future__ import annotations

from .retrieval import SearchResult


def build_answer(query: str, results: list[SearchResult]) -> dict:
    """Compose a grounded, extractive answer from retrieved chunks.

    No generative model is required for the MVP: the answer quotes the most
    relevant retrieved passages and always carries ``path#anchor`` citations so
    every claim can be traced back to the source document.
    """
    if not results:
        return {
            "query": query,
            "answer": "知识库中未检索到相关内容。",
            "citations": [],
            "contexts": [],
        }
    lines = [f"问题：{query}", "", "根据知识库检索到的原文："]
    citations = []
    contexts = []
    for idx, result in enumerate(results, start=1):
        snippet = result.text.strip().replace("\n", " ")
        if len(snippet) > 300:
            snippet = snippet[:300] + "…"
        lines.append(f"[{idx}] {snippet}  —— {result.citation}")
        citations.append(result.citation)
        contexts.append(result.as_dict())
    return {
        "query": query,
        "answer": "\n".join(lines),
        "citations": citations,
        "contexts": contexts,
    }