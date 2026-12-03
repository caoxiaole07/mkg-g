"""Extractive answering with forced per-sentence citations and refusal.

No LLM is involved: sentences are quoted verbatim from retrieved chunks and
each one carries a resolvable ``path#cN`` citation. If nothing supports the
question the answer refuses instead of inventing text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from compiler.tokenizer import normalize, query_terms
from retrieval.search import Hit, HybridRetriever

MIN_SUPPORT_SCORE = 0.02
MAX_SENTENCES = 4
MAX_SENTENCES_PER_HIT = 2
REFUSAL_TEXT = "知识库中没有足够依据回答该问题。"
SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？!?；;])|\n+")


@dataclass
class AnswerSentence:
    text: str
    citations: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, object]:
        return {"text": self.text, "citations": self.citations}


@dataclass
class Answer:
    question: str
    text: str
    sentences: List[AnswerSentence] = field(default_factory=list)
    citations: List[str] = field(default_factory=list)
    supported: bool = False
    reason: str = ""
    hits: List[Hit] = field(default_factory=list)

    def as_dict(self) -> Dict[str, object]:
        return {
            "question": self.question,
            "text": self.text,
            "sentences": [sentence.as_dict() for sentence in self.sentences],
            "citations": self.citations,
            "supported": self.supported,
            "reason": self.reason,
        }


def _split_sentences(text: str) -> List[str]:
    return [part.strip() for part in SENTENCE_SPLIT_RE.split(text) if part and part.strip()]


def answer(
    question: str,
    retriever: HybridRetriever,
    k: int = 5,
    min_score: float = MIN_SUPPORT_SCORE,
) -> Answer:
    hits = retriever.search(question, k=k)
    if not hits or hits[0].scores.get("final", 0.0) < min_score:
        return Answer(
            question=question,
            text=REFUSAL_TEXT,
            supported=False,
            reason="no retrieval hit above the support threshold",
            hits=hits,
        )

    terms = set(query_terms(question)) or {token for token in normalize(question).split() if token}
    chosen: List[AnswerSentence] = []
    seen = set()
    for hit in hits:
        used = 0
        for sentence in _split_sentences(hit.text):
            if len(chosen) >= MAX_SENTENCES or used >= MAX_SENTENCES_PER_HIT:
                break
            normalized = normalize(sentence)
            if len(sentence) < MIN_SENTENCE_CHARS if (MIN_SENTENCE_CHARS := 6) else False:
                continue
            if not any(term in normalized for term in terms):
                continue
            if sentence in seen:
                continue
            seen.add(sentence)
            chosen.append(AnswerSentence(text=sentence, citations=[hit.citation]))
            used += 1

    if not chosen:
        return Answer(
            question=question,
            text=REFUSAL_TEXT,
            supported=False,
            reason="no retrieved sentence supports the question",
            hits=hits,
        )

    rendered = "".join(
        f"{sentence.text} [{'/'.join(sentence.citations)}]" for sentence in chosen
    )
    citations: List[str] = []
    for sentence in chosen:
        for citation in sentence.citations:
            if citation not in citations:
                citations.append(citation)
    return Answer(
        question=question,
        text=rendered,
        sentences=chosen,
        citations=citations,
        supported=True,
        hits=hits,
    )


def verify_faithfulness(answer_obj: Answer, retriever: HybridRetriever) -> Dict[str, object]:
    """Check each sentence is a verbatim substring of a cited chunk."""
    total = len(answer_obj.sentences)
    ungrounded = 0
    details = []
    for sentence in answer_obj.sentences:
        grounded = False
        for citation in sentence.citations:
            hit = retriever.get_by_citation(citation)
            if hit and sentence.text.strip() and sentence.text.strip() in hit.text:
                grounded = True
                break
        if not grounded:
            ungrounded += 1
            details.append({"text": sentence.text, "citations": sentence.citations})
    return {
        "sentences": total,
        "ungrounded": ungrounded,
        "faithfulness": 1.0 if total == 0 else (total - ungrounded) / total,
        "ungrounded_sentences": details,
    }
