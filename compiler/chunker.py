"""Structure-aware chunking with line-accurate anchors.

Chunks never cross a heading, inherit the heading path, and carry the real
line range they came from so a citation can be opened in the source file.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

from vault.okf import OkfDocument

HEADING_RE = __import__("re").compile(r"^(#{1,6})\s+(.*)$")

DEFAULT_MAX_CHARS = 600
DEFAULT_OVERLAP_PARAGRAPHS = 1


@dataclass
class Chunk:
    id: str
    doc_path: str
    ordinal: int
    heading: str
    text: str
    start_line: int
    end_line: int

    @property
    def anchor(self) -> str:
        return f"c{self.ordinal}"


Paragraph = List[Tuple[int, str]]
Section = Tuple[str, List[Paragraph]]


def _sections(doc: OkfDocument) -> List[Section]:
    sections: List[Section] = []
    stack: List[Tuple[int, str]] = []
    heading_path = ""
    buffer: List[Tuple[int, str]] = []

    def flush() -> None:
        paragraphs: List[Paragraph] = []
        current: Paragraph = []
        for lineno, text in buffer:
            if text.strip():
                current.append((lineno, text.rstrip()))
            elif current:
                paragraphs.append(current)
                current = []
        if current:
            paragraphs.append(current)
        if paragraphs:
            sections.append((heading_path, paragraphs))
        buffer.clear()

    fence = ""
    for offset, line in enumerate(doc.body.splitlines()):
        lineno = doc.body_line + offset
        stripped = line.lstrip()
        if fence:
            buffer.append((lineno, line))
            if stripped.startswith(fence):
                fence = ""
            continue
        if stripped.startswith("```") or stripped.startswith("~~~"):
            fence = stripped[:3]
            buffer.append((lineno, line))
            continue
        match = HEADING_RE.match(line)
        if match:
            flush()
            level = len(match.group(1))
            stack = [entry for entry in stack if entry[0] < level]
            stack.append((level, match.group(2).strip()))
            heading_path = " > ".join(entry[1] for entry in stack)
            continue
        buffer.append((lineno, line))
    flush()
    return sections


def _pack(
    heading: str,
    paragraphs: List[Paragraph],
    max_chars: int,
    overlap_paragraphs: int,
) -> List[Tuple[str, str, int, int]]:
    packed: List[Tuple[str, str, int, int]] = []
    current: List[Paragraph] = []
    size = 0

    def measure(para: Paragraph) -> int:
        return sum(len(text) for _, text in para) + 2

    def emit(group: List[Paragraph]) -> None:
        if not group:
            return
        text = "\n\n".join("\n".join(text for _, text in para) for para in group)
        start = group[0][0][0]
        end = group[-1][-1][0]
        packed.append((heading, text, start, end))

    for para in paragraphs:
        para_size = measure(para)
        if current and size + para_size > max_chars:
            emit(current)
            keep = current[-overlap_paragraphs:] if overlap_paragraphs > 0 else []
            current = list(keep)
            size = sum(measure(item) for item in current)
        current.append(para)
        size += para_size
    emit(current)
    return packed


def chunk_document(
    doc: OkfDocument,
    max_chars: int = DEFAULT_MAX_CHARS,
    overlap_paragraphs: int = DEFAULT_OVERLAP_PARAGRAPHS,
) -> List[Chunk]:
    chunks: List[Chunk] = []
    ordinal = 0
    for heading, paragraphs in _sections(doc):
        for heading_text, text, start, end in _pack(heading, paragraphs, max_chars, overlap_paragraphs):
            ordinal += 1
            chunks.append(
                Chunk(
                    id=f"{doc.path}#c{ordinal}",
                    doc_path=doc.path,
                    ordinal=ordinal,
                    heading=heading_text,
                    text=text,
                    start_line=start,
                    end_line=end,
                )
            )
    return chunks
