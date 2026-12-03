"""OKF compile pipeline: documents -> chunks -> embedded index + linked wiki."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from .chunking import chunk_document
from .config import Config
from .embedding import Embedder, get_embedder
from .store import SQLiteStore
from .vault import Document, Vault


@dataclass
class CompileResult:
    documents: int
    chunks: int
    concepts: int
    manifest: dict


def _concepts(docs: list[Document]) -> dict[str, list[str]]:
    """Derive concepts from tags and level-2 headings, mapped to doc paths."""
    concepts: dict[str, list[str]] = defaultdict(list)
    for doc in docs:
        labels = set(doc.tags)
        for line in doc.body.splitlines():
            match = re.match(r"^##\s+(.+)$", line)
            if match and len(match.group(1).strip()) <= 30:
                labels.add(match.group(1).strip())
        for label in sorted(labels):
            concepts[label].append(doc.path)
    return dict(concepts)


def _slug(text: str, fallback: str = "concept") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "-", text.strip().lower()).strip("-")
    return cleaned or fallback


class Compiler:
    def __init__(self, config: Config, store: SQLiteStore, embedder: Embedder | None = None):
        self.config = config
        self.store = store
        self.embedder = embedder or get_embedder()

    def compile(self, max_chars: int = 600, overlap: int = 80) -> CompileResult:
        vault = Vault(self.config.vault)
        docs = vault.load_documents()

        all_chunks = []
        vectors: list[tuple[str, list[float]]] = []
        for doc in docs:
            chunks = chunk_document(doc, max_chars=max_chars, overlap=overlap)
            for chunk in chunks:
                all_chunks.append(chunk.as_dict())
                vectors.append((chunk.id, self.embedder.embed(
                    f"{chunk.title} {chunk.heading} {chunk.text}")))
        self.store.replace_index(documents=[doc.__dict__ for doc in docs],
                                 chunks=all_chunks, vectors=vectors)

        concepts = _concepts(docs)
        self._write_wiki(docs, concepts)
        manifest = {
            "vault": str(self.config.vault),
            "documents": len(docs),
            "chunks": len(all_chunks),
            "concepts": len(concepts),
            "embedder": type(self.embedder).__name__,
            "embedding_dim": self.embedder.dim,
            "files": [doc.path for doc in docs],
        }
        self.config.state.mkdir(parents=True, exist_ok=True)
        self.config.manifest.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return CompileResult(len(docs), len(all_chunks), len(concepts), manifest)

    def _write_wiki(self, docs: list[Document], concepts: dict[str, list[str]]) -> None:
        wiki = self.config.wiki
        wiki.mkdir(parents=True, exist_ok=True)
        by_path = {doc.path: doc for doc in docs}
        for doc in docs:
            page = wiki / (doc.path.replace("/", "__").removesuffix(".md") + ".md")
            related = set()
            doc_tags = set(doc.tags)
            for other in docs:
                if other.path != doc.path and doc_tags & set(other.tags):
                    related.add(other.path)
            lines = [
                "---",
                "type: generated",
                f"title: {doc.title}",
                "---",
                "",
                f"# {doc.title}",
                "",
                f"> 来源：`{doc.path}` · type: `{doc.type}`",
                "",
                doc.summary or "(no summary)",
                "",
                "## 相关文档",
                "",
            ]
            lines += [f"- [{by_path[p].title}]({p})" for p in sorted(related)] or ["- (none)"]
            lines += ["", "## 概念", ""]
            doc_concepts = [c for c, paths in concepts.items() if doc.path in paths]
            lines += [f"- {c}" for c in doc_concepts] or ["- (none)"]
            page.write_text("\n".join(lines) + "\n", encoding="utf-8")

        index_lines = ["---", "type: generated", "title: Wiki Index", "---", "",
                       "# Wiki Index", "",
                       f"> Auto-generated from `{self.config.vault.name}/`", "",
                       "## Documents", ""]
        index_lines += [f"- [{d.title}]({d.path.replace('/', '__').removesuffix('.md')}.md)"
                        f" · `{d.type}`" for d in docs]
        index_lines += ["", "## Concepts", ""]
        for label, paths in sorted(concepts.items()):
            index_lines.append(f"- **{label}**: " + ", ".join(f"`{p}`" for p in sorted(paths)))
        (wiki / "index.md").write_text("\n".join(index_lines) + "\n", encoding="utf-8")

    def concept_counts(self) -> Counter:
        return Counter({k: len(v) for k, v in _concepts(Vault(self.config.vault)
                                                        .load_documents()).items()})