"""OKF vault: load, validate and re-generate the single-entry index."""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

from vault.frontmatter import parse_document

OKF_TYPES = ("concept", "howto", "reference", "decision", "metric")
INDEX_FILENAME = "index.md"


@dataclass
class OkfDocument:
    path: str  # POSIX-style path relative to the vault root
    meta: Dict[str, object]
    body: str
    body_line: int = 1
    checksum: str = ""

    @property
    def doc_id(self) -> str:
        value = self.meta.get("id")
        if isinstance(value, str) and value.strip():
            return value.strip()
        return Path(self.path).stem

    @property
    def type(self) -> str:
        value = self.meta.get("type")
        return value.strip() if isinstance(value, str) else ""

    @property
    def title(self) -> str:
        value = self.meta.get("title")
        if isinstance(value, str) and value.strip():
            return value.strip()
        return Path(self.path).stem

    @property
    def summary(self) -> str:
        value = self.meta.get("summary")
        return value.strip() if isinstance(value, str) else ""

    @property
    def tags(self) -> List[str]:
        return _as_list(self.meta.get("tags"))

    @property
    def links(self) -> List[str]:
        return _as_list(self.meta.get("links"))


def _as_list(value: object) -> List[str]:
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        return [part.strip() for part in value.split(",") if part.strip()]
    return []


@dataclass
class CheckReport:
    ok: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    documents: int = 0
    types: Dict[str, int] = field(default_factory=dict)
    index_path: str = ""

    def as_dict(self) -> Dict[str, object]:
        return {
            "ok": self.ok,
            "errors": self.errors,
            "warnings": self.warnings,
            "documents": self.documents,
            "types": self.types,
            "index_path": self.index_path,
        }


class Vault:
    """A directory of OKF Markdown files rooted at ``index.md``."""

    def __init__(self, root: str | os.PathLike) -> None:
        self.root = Path(root)

    def _iter_files(self) -> List[Path]:
        if not self.root.exists():
            return []
        files: List[Path] = []
        for path in sorted(self.root.rglob("*.md")):
            rel_parts = path.relative_to(self.root).parts
            if any(
                part.startswith(".") or part.startswith("_") or part in ("node_modules", "__pycache__")
                for part in rel_parts
            ):
                continue
            if path.name == INDEX_FILENAME:
                continue
            files.append(path)
        return files

    def load(self) -> List[OkfDocument]:
        docs: List[OkfDocument] = []
        for path in self._iter_files():
            text = path.read_text(encoding="utf-8")
            meta, body, body_line = parse_document(text)
            rel = path.relative_to(self.root).as_posix()
            checksum = hashlib.sha256(text.encode("utf-8")).hexdigest()
            docs.append(
                OkfDocument(path=rel, meta=meta, body=body, body_line=body_line, checksum=checksum)
            )
        return docs

    def check(self) -> CheckReport:
        errors: List[str] = []
        warnings: List[str] = []
        type_counts: Dict[str, int] = {name: 0 for name in OKF_TYPES}

        index_file = self.root / INDEX_FILENAME
        if not self.root.exists():
            errors.append(f"vault root not found: {self.root}")
        if not index_file.exists():
            errors.append("index.md is missing (OKF requires one index, one truth)")

        docs = self.load()
        seen_ids: Dict[str, str] = {}
        for doc in docs:
            if not doc.meta:
                errors.append(f"{doc.path}: missing YAML frontmatter")
                continue
            if not doc.type:
                errors.append(f"{doc.path}: missing frontmatter field 'type'")
            elif doc.type not in OKF_TYPES:
                errors.append(
                    f"{doc.path}: invalid type '{doc.type}' (expected one of {', '.join(OKF_TYPES)})"
                )
            else:
                type_counts[doc.type] += 1
            if not doc.meta.get("title"):
                errors.append(f"{doc.path}: missing frontmatter field 'title'")
            doc_id = doc.doc_id
            if doc_id in seen_ids:
                errors.append(f"duplicate id '{doc_id}' in {doc.path} and {seen_ids[doc_id]}")
            else:
                seen_ids[doc_id] = doc.path

        for doc in docs:
            for link in doc.links:
                if link not in seen_ids:
                    warnings.append(f"{doc.path}: link '{link}' does not resolve to a document id")

        return CheckReport(
            ok=not errors,
            errors=errors,
            warnings=warnings,
            documents=len(docs),
            types=type_counts,
            index_path=str(index_file),
        )

    def write_index(self) -> str:
        """Regenerate ``index.md`` from frontmatter. Deterministic and idempotent."""
        docs = self.load()
        lines = [
            "# 知识库索引",
            "",
            "> 本文件由 `mkg vault index` 生成，是 vault 的唯一入口（one index, one truth）。",
            "",
        ]
        for type_name in OKF_TYPES:
            bucket = sorted((d for d in docs if d.type == type_name), key=lambda d: d.path)
            if not bucket:
                continue
            lines.append(f"## {type_name}")
            lines.append("")
            for doc in bucket:
                suffix = f" — {doc.summary}" if doc.summary else ""
                lines.append(f"- [{doc.title}]({doc.path}){suffix}")
            lines.append("")
        text = "\n".join(lines).rstrip("\n") + "\n"
        target = self.root / INDEX_FILENAME
        self.root.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        return str(target)
