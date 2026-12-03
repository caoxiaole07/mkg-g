"""Fixed question set + Recall@k / MRR baseline for the MVP.

Run: python3 -m tests.metrics_baseline
"""

from __future__ import annotations

import tempfile

from mkg.cli import main
from mkg.config import resolve_config
from mkg.retrieval import HybridRetriever
from mkg.store import SQLiteStore

QUESTIONS = [
    ("错误码 ERR_CONN_REFUSED 是什么含义", "reference/errors.md"),
    ("混合检索如何融合 BM25 与向量", "concepts/rag.md"),
    ("本地知识库怎么启动", "howto/install.md"),
    ("本期使用什么语言和存储", "decisions/stack.md"),
]


def evaluate(k: int = 3) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        main(["init", "--root", tmp, "--with-samples"])
        main(["compile", "--root", tmp])
        config = resolve_config(root=tmp)
        with SQLiteStore(config.db) as store:
            retriever = HybridRetriever(store)
            hits = 0
            reciprocal_rank = 0.0
            for query, expected in QUESTIONS:
                results = retriever.search(query, k=k)
                docs = [r.doc_path for r in results]
                if expected in docs:
                    hits += 1
                    reciprocal_rank += 1.0 / (docs.index(expected) + 1)
        total = len(QUESTIONS)
        return {
            "k": k,
            "questions": total,
            f"recall@{k}": round(hits / total, 4),
            "mrr": round(reciprocal_rank / total, 4),
        }


if __name__ == "__main__":
    print(evaluate())