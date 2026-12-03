"""Hybrid retriever: three channels, RRF fusion, rerank, citable hits."""
from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from compiler.embedder import HashingEmbedder
from retrieval.bm25 import BM25Index
from retrieval.fusion import rrf
from retrieval.graph import build_graph, graph_neighbors
from retrieval.rerank import HeuristicReranker
from retrieval.vector import VectorIndex
from storage import connect, get_meta

CANDIDATE_POOL = 20
RRF_K = 60
GRAPH_WEIGHT = 0.5


@dataclass
class Hit:
    chunk_id: str
    doc_path: str
    doc_id: str
    title: str
    doc_type: str
    heading: str
    text: str
    start_line: int
    end_line: int
    ordinal: int
    scores: Dict[str, float] = field(default_factory=dict)

    @property
    def anchor(self) -> str:
        return f"c{self.ordinal}"

    @property
    def citation(self) -> str:
        return f"{self.doc_path}#{self.anchor}"

    @property
    def locator(self) -> str:
        return f"{self.doc_path}#L{self.start_line}-L{self.end_line}"

    def as_dict(self) -> Dict[str, object]:
        return {
            "chunk_id": self.chunk_id,
            "doc_path": self.doc_path,
            "doc_id": self.doc_id,
            "title": self.title,
            "doc_type": self.doc_type,
            "heading": self.heading,
            "text": self.text,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "citation": self.citation,
            "locator": self.locator,
            "scores": self.scores,
        }


class HybridRetriever:
    def __init__(self, db_path: str, embedder: Optional[object] = None, use_graph: bool = False) -> None:
        self.db_path = db_path
        self.embedder = embedder or HashingEmbedder()
        self.use_graph = use_graph
        self._loaded = False
        self._chunks: Dict[str, Dict[str, object]] = {}
        self._documents: Dict[str, Dict[str, object]] = {}
        self._bm25: Optional[BM25Index] = None
        self._vectors: Optional[VectorIndex] = None
        self._graph: Dict[str, set] = {}
        self._reranker = HeuristicReranker()
        self.fingerprint = ""

    # ------------------------------------------------------------------ load
    def _load(self) -> None:
        if self._loaded:
            return
        conn = connect(self.db_path)
        try:
            self.fingerprint = get_meta(conn, "index_fingerprint")
            for row in conn.execute(
                "SELECT path, doc_id, type, title, summary, tags, links FROM documents"
            ):
                self._documents[row["path"]] = dict(row)
            for row in conn.execute(
                "SELECT id, doc_path, ordinal, heading, text, start_line, end_line FROM chunks"
            ):
                self._chunks[row["id"]] = dict(row)
            vectors: Dict[str, List[float]] = {}
            for row in conn.execute("SELECT chunk_id, dim, data FROM vectors"):
                dim = int(row["dim"])
                vectors[row["chunk_id"]] = list(struct.unpack(f"<{dim}f", row["data"]))
        finally:
            conn.close()
        self._bm25 = BM25Index(self._chunks.values())
        self._vectors = VectorIndex(vectors)
        self._graph = build_graph(self._documents.values())
        self._loaded = True

    # ------------------------------------------------------------------ search
    def search(self, query: str, k: int = 5, graph: Optional[bool] = None) -> List[Hit]:
        if not query or not str(query).strip():
            return []
        self._load()
        use_graph = self.use_graph if graph is None else graph

        bm25_scores = dict(self._bm25.search(query, limit=CANDIDATE_POOL))
        vector_scores = dict(self._vectors.search(self.embedder.embed(query), limit=CANDIDATE_POOL))
        rankings: Dict[str, List[str]] = {
            "bm25": list(bm25_scores.keys()),
            "vector": list(vector_scores.keys()),
        }
        weights: Dict[str, float] = {}

        if use_graph:
            prelim = rrf(rankings, k=RRF_K)
            seed_docs = []
            for chunk_id, _ in prelim:
                doc_path = str(self._chunks[chunk_id]["doc_path"])
                if doc_path not in seed_docs:
                    seed_docs.append(doc_path)
                if len(seed_docs) >= 3:
                    break
            neighbor_docs = graph_neighbors(self._graph, seed_docs)
            neighbor_ids = [
                chunk_id
                for chunk_id in sorted(
                    self._chunks,
                    key=lambda cid: (str(self._chunks[cid]["doc_path"]), int(self._chunks[cid]["ordinal"])),
                )
                if str(self._chunks[chunk_id]["doc_path"]) in neighbor_docs
            ]
            rankings["graph"] = neighbor_ids[:CANDIDATE_POOL]
            weights["graph"] = GRAPH_WEIGHT

        if not rankings["bm25"] and not rankings["vector"] and not rankings.get("graph"):
            return []

        fused = rrf(rankings, k=RRF_K, weights=weights)
        candidates = []
        for chunk_id, rrf_score in fused[:CANDIDATE_POOL]:
            chunk = self._chunks.get(chunk_id)
            if not chunk:
                continue
            candidates.append(
                {
                    "chunk_id": chunk_id,
                    "text": str(chunk["text"]),
                    "rrf": rrf_score,
                    "vector": vector_scores.get(chunk_id, 0.0),
                    "bm25": bm25_scores.get(chunk_id, 0.0),
                    "graph": GRAPH_WEIGHT / RRF_K if chunk_id in set(rankings.get("graph", [])) else 0.0,
                }
            )

        reranked = self._reranker.rerank(query, candidates, top_k=k)
        hits: List[Hit] = []
        for candidate in reranked:
            chunk = self._chunks[str(candidate["chunk_id"])]
            doc = self._documents.get(str(chunk["doc_path"]), {})
            hits.append(
                Hit(
                    chunk_id=str(chunk["id"]),
                    doc_path=str(chunk["doc_path"]),
                    doc_id=str(doc.get("doc_id") or ""),
                    title=str(doc.get("title") or ""),
                    doc_type=str(doc.get("type") or ""),
                    heading=str(chunk.get("heading") or ""),
                    text=str(chunk["text"]),
                    start_line=int(chunk["start_line"]),
                    end_line=int(chunk["end_line"]),
                    ordinal=int(chunk["ordinal"]),
                    scores={
                        "bm25": float(candidate["bm25"]),
                        "vector": float(candidate["vector"]),
                        "graph": float(candidate["graph"]),
                        "rrf": float(candidate["rrf"]),
                        "final": float(candidate["final"]),
                    },
                )
            )
        return hits

    # ------------------------------------------------------------------ lookup
    def get_by_citation(self, citation: str) -> Optional[Hit]:
        if not citation or "#" not in citation:
            return None
        self._load()
        doc_path, _, anchor = citation.partition("#")
        chunk_id = f"{doc_path}#{anchor}"
        chunk = self._chunks.get(chunk_id)
        if not chunk:
            return None
        doc = self._documents.get(doc_path, {})
        return Hit(
            chunk_id=chunk_id,
            doc_path=doc_path,
            doc_id=str(doc.get("doc_id") or ""),
            title=str(doc.get("title") or ""),
            doc_type=str(doc.get("type") or ""),
            heading=str(chunk.get("heading") or ""),
            text=str(chunk["text"]),
            start_line=int(chunk["start_line"]),
            end_line=int(chunk["end_line"]),
            ordinal=int(chunk["ordinal"]),
            scores={},
        )

    def documents(self) -> Dict[str, Dict[str, object]]:
        self._load()
        return dict(self._documents)

    def chunks(self) -> Dict[str, Dict[str, object]]:
        self._load()
        return dict(self._chunks)

    def graph(self) -> Dict[str, set]:
        self._load()
        return {node: set(neighbors) for node, neighbors in self._graph.items()}
