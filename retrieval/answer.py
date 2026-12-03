"""Extractive answering with forced per-sentence citations and refusal.

No LLM is involved: sentences are quoted verbatim from retrieved chunks and
each one carries a resolvable ``path#cN`` citation. If nothing supports the
question the answer refuses instead of inventing text.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Dict, List

from compiler.tokenizer import normalize, query_terms, tokenize
from retrieval.search import Hit, HybridRetriever

MIN_SUPPORT_SCORE = 0.02
MAX_SENTENCES = 3
MIN_SENTENCE_CHARS = 6
GENERIC_TERMS = {
    "默认", "一般", "可能", "可以", "需要", "使用", "进行", "通过", "这个", "那个",
    "如何", "怎么", "什么", "多少", "哪些", "时候", "是否", "我们", "它们", "一个",
    "等于", "参数", "默认值",
}
# CJK bigrams that straddle function words are grammatical bridges, not evidence.
# Dropping them stops "宇宙的年龄是多少" from matching the "是多" inside an
# unrelated sentence such as "交接是多 Agent 协作的断点续传".
BRIDGE_CHARS = set("的了是在和与及而也都就这那么多少如何怎什哪时候需要可以于等")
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


def _evidence_terms(question: str) -> set:
    """Query terms that can justify quoting a sentence.

    Bigrams containing function words (的/是/多/...), generic question words and
    bridging terms are removed so a single grammatical overlap cannot turn an
    unrelated sentence into a "supported" answer.
    """
    return {
        term
        for term in query_terms(question)
        if term not in GENERIC_TERMS and not (set(term) & BRIDGE_CHARS)
    }


def _idf_table(retriever: HybridRetriever) -> Dict[str, float]:
    """Document frequency over the compiled chunks, for sentence relevance."""
    cached = getattr(retriever, "_answer_idf", None)
    if cached is not None:
        return cached
    chunks = retriever.chunks()
    total = max(len(chunks), 1)
    df: Dict[str, int] = {}
    for chunk in chunks.values():
        for token in set(tokenize(str(chunk.get("text", "")))):
            df[token] = df.get(token, 0) + 1
    table = {token: math.log(1.0 + total / (1.0 + freq)) for token, freq in df.items()}
    setattr(retriever, "_answer_idf", table)
    return table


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

    terms = _evidence_terms(question)
    numeric_terms = {term for term in terms if any(ch.isdigit() for ch in term)}
    idf = _idf_table(retriever)

    # Score every candidate sentence by the IDF mass of the query terms it
    # covers, then keep only sentences close to the best one. This is what
    # stops a sentence that merely shares the word "模型" from being quoted.
    candidates = []
    sentences_by_hit = {}
    for hit_rank, hit in enumerate(hits):
        sentences = _split_sentences(hit.text)
        sentences_by_hit[hit_rank] = (sentences, hit)
        for position, sentence in enumerate(sentences):
            if len(sentence) < MIN_SENTENCE_CHARS:
                continue
            normalized = normalize(sentence)
            matched = {term for term in terms if term in normalized}
            if not (matched - GENERIC_TERMS) and not (matched & numeric_terms):
                continue
            weight = sum(idf.get(term, 1.0) for term in matched)
            candidates.append((weight, -hit_rank, position, sentence, hit.citation))
    if not candidates:
        return Answer(
            question=question,
            text=REFUSAL_TEXT,
            supported=False,
            reason="no retrieved sentence supports the question",
            hits=hits,
        )

    best = max(item[0] for item in candidates) or 1.0
    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
    chosen: List[AnswerSentence] = []
    seen = set()
    top_hit_rank = None
    top_position = None
    for weight, neg_rank, position, sentence, citation in candidates:
        if weight < best * 0.55:
            break
        if sentence in seen:
            continue
        seen.add(sentence)
        if not chosen:
            top_hit_rank = -neg_rank
            top_position = position
        chosen.append(AnswerSentence(text=sentence, citations=[citation]))
        if len(chosen) >= MAX_SENTENCES:
            break

    # Enumerations ("type 字段支持…" then "合法取值是 …") split across sentence
    # boundaries; keep the sentence that immediately follows the best hit so the
    # answer is complete instead of a dangling pointer.
    if chosen and top_hit_rank is not None and len(chosen) < MAX_SENTENCES:
        sentences, hit = sentences_by_hit[top_hit_rank]
        follow_index = top_position + 1
        if follow_index < len(sentences):
            follow = sentences[follow_index]
            continuation = ("合法", "包括", "即", "例如", "如下", "-", "分别是", "取值")
            if (
                follow not in seen
                and len(follow) >= MIN_SENTENCE_CHARS
                and follow.lstrip().startswith(continuation)
            ):
                chosen.insert(1, AnswerSentence(text=follow, citations=[hit.citation]))

    rendered = "\n".join(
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
