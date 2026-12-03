"""Structure-aware chunking with stable, citable anchors."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .vault import Document

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_SLUG = re.compile(r"[^A-Za-z0-9\u4e00-\u9fff]+")


@dataclass
class Chunk:
    id: str
    doc_path: str
    anchor: str
    heading: str
    text: str
    position: int
    doc_type: str
    title: str
    tags: list[str]

    @property
    def citation(self) -> str:
        return f"{self.doc_path}#{self.anchor}"

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "doc_path": self.doc_path,
            "anchor": self.anchor,
            "heading": self.heading,
            "text": self.text,
            "position": self.position,
            "doc_type": self.doc_type,
            "title": self.title,
            "tags": self.tags,
            "citation": self.citation,
        }


def _slug(text: str, fallback: str = "section") -> str:
    cleaned = _SLUG.sub("-", text.strip().lower()).strip("-")
    return cleaned or fallback


def _sections(body: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in body.splitlines():
        match = _HEADING.match(line)
        if match and len(match.group(1)) >= 2:
            sections.append((match.group(2).strip(), []))
        else:
            sections[-1][1].append(line)
    return [(title, "\n".join(lines).strip()) for title, lines in sections]


def _split(text: str, max_chars: int, overlap: int) -> list[str]:
    if len(text) <= max_chars:
        return [text] if text.strip() else []
    pieces: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            boundary = max(text.rfind("\n\n", start, end), text.rfind("。", start, end))
            if boundary > start + max_chars // 2:
                end = boundary + 1
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return pieces


def chunk_document(doc: Document, max_chars: int = 600, overlap: int = 80) -> list[Chunk]:
    chunks: list[Chunk] = []
    section_counts: dict[str, int] = {}
    for section_title, section_text in _sections(doc.body):
        base = _slug(section_title or doc.stem)
        count = section_counts.get(base, 0)
        for piece in _split(section_text, max_chars, overlap):
            section_counts[base] = count + 1
            anchor = base if count == 0 else f"{base}-{count}"
            chunk_id = f"{doc.path}#{anchor}"
            chunks.append(Chunk(
                id=chunk_id,
                doc_path=doc.path,
                anchor=anchor,
                heading=section_title or doc.title,
                text=piece,
                position=len(chunks),
                doc_type=doc.type,
                title=doc.title,
                tags=doc.tags,
            ))
            count += 1
    return chunks