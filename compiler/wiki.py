"""Emit the interlinked wiki: concept pages + document pages + a wiki index.

The vault stays the single source of truth; ``_wiki/`` is a derived, disposable
view (safe to delete and rebuild) that makes the compiled knowledge readable by
humans and by agents that prefer a pre-linked page over raw chunk search.
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List

from compiler.chunker import Chunk
from vault.okf import OkfDocument


@dataclass
class WikiReport:
    root: str
    pages: int = 0
    concepts: int = 0
    documents: int = 0
    paths: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, object]:
        return {
            "root": self.root,
            "pages": self.pages,
            "concepts": self.concepts,
            "documents": self.documents,
            "paths": self.paths,
        }


def _slug(text: str) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff\-]+", "-", text.strip().lower())
    return cleaned.strip("-") or "page"


def _doc_slug(doc_path: str) -> str:
    return _slug(doc_path.replace("/", "-").replace(".md", ""))


def build_wiki(
    vault_root: str,
    documents: Iterable[OkfDocument],
    chunks_by_doc: Dict[str, List[Chunk]],
    root: str = "",
) -> WikiReport:
    docs = sorted(documents, key=lambda doc: doc.path)
    target = Path(root) if root else Path(vault_root) / "_wiki"
    if target.exists():
        shutil.rmtree(target)
    (target / "concepts").mkdir(parents=True, exist_ok=True)
    (target / "docs").mkdir(parents=True, exist_ok=True)

    report = WikiReport(root=str(target), documents=len(docs))
    by_concept: Dict[str, List[OkfDocument]] = {}
    by_id = {doc.doc_id: doc for doc in docs}
    for doc in docs:
        for tag in doc.tags:
            by_concept.setdefault(tag.strip(), []).append(doc)
        page = target / "docs" / f"{_doc_slug(doc.path)}.md"
        page.write_text(_render_doc_page(doc, chunks_by_doc.get(doc.path, []), by_id), encoding="utf-8")
        report.pages += 1
        report.paths.append(page.relative_to(target).as_posix())

    for concept, members in sorted(by_concept.items()):
        page = target / "concepts" / f"{_slug(concept)}.md"
        page.write_text(_render_concept_page(concept, members), encoding="utf-8")
        report.pages += 1
        report.concepts += 1
        report.paths.append(page.relative_to(target).as_posix())

    (target / "index.md").write_text(_render_index(docs, by_concept), encoding="utf-8")
    report.pages += 1
    report.paths.append("index.md")
    return report


def _render_doc_page(doc: OkfDocument, chunks: List[Chunk], by_id: Dict[str, OkfDocument]) -> str:
    lines = [
        "---",
        f"id: wiki-{_doc_slug(doc.path)}",
        "type: concept",
        f"title: {doc.title}（编译视图）",
        f"summary: {doc.summary or doc.title}",
        "tags: [" + ", ".join(doc.tags) + "]",
        "---",
        "",
        f"# {doc.title}",
        "",
        f"> 原文：`{doc.path}` · 类型：{doc.type}",
        "",
        doc.summary or "",
        "",
        "## 段落锚点",
        "",
    ]
    for chunk in chunks:
        lines.append(f"- `{doc.path}#{chunk.anchor}` L{chunk.start_line}-L{chunk.end_line} — {chunk.heading}")
    related = [by_id[link] for link in doc.links if link in by_id]
    if related:
        lines.extend(["", "## 相关文档", ""])
        for other in related:
            lines.append(f"- [{other.title}](../docs/{_doc_slug(other.path)}.md) — `{other.path}`")
    return "\n".join(line for line in lines if line is not None) + "\n"


def _render_concept_page(concept: str, members: List[OkfDocument]) -> str:
    lines = [
        "---",
        f"id: wiki-concept-{_slug(concept)}",
        "type: concept",
        f"title: 概念 · {concept}",
        f"summary: {concept} 关联的 {len(members)} 篇文档",
        "---",
        "",
        f"# 概念 · {concept}",
        "",
    ]
    for doc in members:
        lines.append(f"- [{doc.title}](../docs/{_doc_slug(doc.path)}.md) — {doc.summary or doc.type}")
        lines.append(f"  - 原文：`{doc.path}`")
    return "\n".join(lines) + "\n"


def _render_index(docs: List[OkfDocument], by_concept: Dict[str, List[OkfDocument]]) -> str:
    lines = [
        "# 编译视图索引",
        "",
        "> 由 `mkg compile` 从 OKF vault 生成，可随时删除重建；原文以 `index.md` 为准。",
        "",
        "## 概念",
        "",
    ]
    for concept in sorted(by_concept):
        lines.append(f"- [{concept}](concepts/{_slug(concept)}.md) — {len(by_concept[concept])} 篇")
    lines.extend(["", "## 文档", ""])
    for doc in docs:
        lines.append(f"- [{doc.title}](docs/{_doc_slug(doc.path)}.md) — `{doc.path}`")
    return "\n".join(lines) + "\n"
