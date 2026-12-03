"""Hybrid retrieval: BM25 + dense vectors -> RRF -> token-overlap rerank."""

from __future__ import annotations

from dataclasses import dataclass

from .bm25 import BM25Index
from .embedding import Embedder, cosine, get_embedder
from .store import SQLiteStore
from .tokenize import tokenize

RRF_K = 60


@dataclass
class SearchResult:
    chunk_id: str
    citation: str
    text: str
    heading: str
    title: str
    doc_path: str
    doc_type: str
    score: float
    rrf: float
    rerank: float

    def as_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "citation": self.citation,
            "text": self.text,
            "heading": self.heading,
            "title": self.title,
            "doc_path": self.doc_path,
            "doc_type": self.doc_type,
            "score": self.score,
        }


class HybridRetriever:
    def __init__(self, store: SQLiteStore, embedder: Embedder | None = None):
        self.store = store
        self.embedder = embedder or get_embedder()
        self.chunks = {c["id"]: c for c in store.chunks()}
        self.vectors = store.vectors()
        self.bm25 = BM25Index()
        for chunk in self.chunks.values():
            self.bm25.add(chunk["id"], f"{chunk['title']} {chunk['heading']} {chunk['text']}")

    @property
    def ready(self) -> bool:
        return bool(self.chunks)

    def _vector_search(self, query: str, k: int) -> list[tuple[str, float]]:
        qvec = self.embedder.embed(query)
        scored = [(cid, cosine(qvec, vec)) for cid, vec in self.vectors.items()]
        scored.sort(key=lambda kv: (-kv[1], kv[0]))
        return scored[:k]

    def _rrf(self, *rankings: list[tuple[str, float]]) -> dict[str, float]:
        fused: dict[str, float] = {}
        for ranking in rankings:
            for rank, (cid, _score) in enumerate(ranking, start=1):
                fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + rank)
        return fused

    @staticmethod
    def _rerank(query: str, chunk: dict) -> float:
        q = set(tokenize(query))
        if not q:
            return 0.0
        text = set(tokenize(f"{chunk['title']} {chunk['heading']} {chunk['text']}"))
        overlap = len(q & text) / len(q)
        phrase = 1.0 if query.strip() and query.strip() in chunk["text"] else 0.0
        return overlap + 0.25 * phrase

    def search(self, query: str, k: int = 5, candidate_k: int = 20) -> list[SearchResult]:
        if not query.strip() or not self.chunks:
            return []
        sparse = self.bm25.search(query, k=candidate_k)
        dense = self._vector_search(query, k=candidate_k)
        fused = self._rrf(sparse, dense)
        reranked = []
        for cid, rrf in fused.items():
            chunk = self.chunks[cid]
            reranked.append((cid, rrf, self._rerank(query, chunk)))
        reranked.sort(key=lambda item: (-item[2], -item[1], item[0]))
        results: list[SearchResult] = []
        for cid, rrf, rerank in reranked[:k]:
            chunk = self.chunks[cid]
            results.append(SearchResult(
                chunk_id=cid,
                citation=chunk["citation"],
                text=chunk["text"],
                heading=chunk["heading"],
                title=chunk["title"],
                doc_path=chunk["doc_path"],
                doc_type=chunk["doc_type"],
                score=round(rrf + rerank, 6),
                rrf=rrf,
                rerank=rerank,
            ))
        return results