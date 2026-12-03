"""Component-level and end-to-end evaluation over a fixed question set."""
from __future__ import annotations

import json
from typing import Dict, List

from retrieval.answer import answer, verify_faithfulness
from retrieval.search import HybridRetriever

VALID_TYPES = ("exact", "semantic", "aggregate", "negative")
POSITIVE_TYPES = ("exact", "semantic", "aggregate")


def load_questions(path: str) -> List[Dict[str, object]]:
    questions: List[Dict[str, object]] = []
    with open(path, "r", encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError as exc:
                raise ValueError(f"{path}:{lineno}: invalid JSON ({exc})") from exc
            missing = [key for key in ("id", "type", "query") if not row.get(key)]
            if missing:
                raise ValueError(f"{path}:{lineno}: missing fields {', '.join(missing)}")
            if row["type"] not in VALID_TYPES:
                raise ValueError(f"{path}:{lineno}: unknown type {row['type']!r}")
            row.setdefault("expected_docs", [])
            if not isinstance(row["expected_docs"], list):
                raise ValueError(f"{path}:{lineno}: expected_docs must be a list")
            if row["type"] != "negative" and not row["expected_docs"]:
                raise ValueError(f"{path}:{lineno}: expected_docs must not be empty for {row['type']}")
            questions.append(row)
    if not questions:
        raise ValueError(f"{path}: no questions found")
    return questions


def _recall(expected: List[str], retrieved: List[str]) -> float:
    if not expected:
        return 0.0
    hit = sum(1 for doc in expected if doc in retrieved)
    return hit / len(expected)


def _reciprocal_rank(expected: List[str], retrieved: List[str]) -> float:
    for rank, doc in enumerate(retrieved, start=1):
        if doc in expected:
            return 1.0 / rank
    return 0.0


def evaluate(retriever: HybridRetriever, questions: List[Dict[str, object]], k: int = 5) -> Dict[str, object]:
    rows = []
    for question in questions:
        result = answer(str(question["query"]), retriever, k=k)
        faith = verify_faithfulness(result, retriever)
        if question["type"] == "negative":
            refused = (not result.supported) and not result.citations
            rows.append(
                {
                    "id": question["id"],
                    "type": question["type"],
                    "query": question["query"],
                    "expected_docs": [],
                    "retrieved_docs": [],
                    "recall": 0.0,
                    "mrr": 0.0,
                    "hit": False,
                    "citations": list(result.citations),
                    "answer_supported": result.supported,
                    "refused": refused,
                    "faithfulness": round(float(faith["faithfulness"]), 6),
                    "answer_text": result.text,
                }
            )
            continue

        hits = retriever.search(str(question["query"]), k=k)
        retrieved_docs: List[str] = []
        for hit in hits:
            if hit.doc_path not in retrieved_docs:
                retrieved_docs.append(hit.doc_path)
        expected = [str(doc) for doc in question["expected_docs"]]
        rows.append(
            {
                "id": question["id"],
                "type": question["type"],
                "query": question["query"],
                "expected_docs": expected,
                "retrieved_docs": retrieved_docs,
                "recall": round(_recall(expected, retrieved_docs), 6),
                "mrr": round(_reciprocal_rank(expected, retrieved_docs), 6),
                "hit": bool(set(expected) & set(retrieved_docs)),
                "citations": list(result.citations),
                "answer_supported": result.supported,
                "faithfulness": round(float(faith["faithfulness"]), 6),
                "answer_text": result.text,
            }
        )

    positives = [row for row in rows if row["type"] in POSITIVE_TYPES]
    negatives = [row for row in rows if row["type"] == "negative"]
    count = len(positives) or 1
    by_type: Dict[str, Dict[str, float]] = {}
    for type_name in POSITIVE_TYPES:
        bucket = [row for row in positives if row["type"] == type_name]
        if bucket:
            by_type[type_name] = {
                "questions": len(bucket),
                "recall_at_k": round(sum(row["recall"] for row in bucket) / len(bucket), 6),
                "mrr": round(sum(row["mrr"] for row in bucket) / len(bucket), 6),
                "hit_rate": round(sum(1.0 for row in bucket if row["hit"]) / len(bucket), 6),
            }

    metrics = {
        "recall_at_k": round(sum(float(row["recall"]) for row in positives) / count, 6),
        "mrr": round(sum(float(row["mrr"]) for row in positives) / count, 6),
        "hit_rate": round(sum(1.0 for row in positives if row["hit"]) / count, 6),
        "faithfulness": round(sum(float(row["faithfulness"]) for row in positives) / count, 6),
        "answer_rate": round(sum(1.0 for row in positives if row["answer_supported"]) / count, 6),
        "refusal_rate": round(
            sum(1.0 for row in negatives if row["refused"]) / (len(negatives) or 1), 6
        ),
    }
    return {
        "k": k,
        "questions": len(rows),
        "negative_questions": len(negatives),
        "index_fingerprint": retriever.fingerprint,
        "embedder_version": getattr(retriever.embedder, "version", ""),
        "metrics": metrics,
        "by_type": by_type,
        "per_question": rows,
    }
