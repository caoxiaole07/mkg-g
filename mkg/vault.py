"""OKF vault loading and validation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import frontmatter

VALID_TYPES = ("concept", "howto", "reference", "decision", "metric")
INDEX_FILE = "index.md"
_EXCLUDED_DIRS = {"_wiki", "_build", ".git", ".mkg", "__pycache__", "node_modules"}
_LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


@dataclass
class Document:
    path: str
    type: str
    title: str
    tags: list[str]
    summary: str
    body: str
    meta: dict = field(default_factory=dict)

    @property
    def stem(self) -> str:
        return Path(self.path).stem


@dataclass
class ValidationResult:
    ok: bool
    errors: list[str]
    warnings: list[str]

    def as_dict(self) -> dict:
        return {"ok": self.ok, "errors": self.errors, "warnings": self.warnings}


class Vault:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _iter_files(self):
        for path in sorted(self.root.rglob("*.md")):
            rel = path.relative_to(self.root)
            if any(part in _EXCLUDED_DIRS for part in rel.parts):
                continue
            yield path, rel.as_posix()

    @staticmethod
    def _title_from(path: str, meta: dict, body: str) -> str:
        if meta.get("title"):
            return str(meta["title"])
        for line in body.splitlines():
            if line.startswith("# "):
                return line[2:].strip()
        return Path(path).stem

    @staticmethod
    def _summary_from(meta: dict, body: str) -> str:
        if meta.get("summary"):
            return str(meta["summary"])
        paragraph: list[str] = []
        for line in body.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                if paragraph:
                    break
                continue
            paragraph.append(stripped)
        return " ".join(paragraph)[:240]

    def load_documents(self) -> list[Document]:
        docs: list[Document] = []
        for path, rel in self._iter_files():
            if rel == INDEX_FILE:
                continue
            meta, body = frontmatter.parse(path.read_text(encoding="utf-8"))
            tags = meta.get("tags") or []
            if isinstance(tags, str):
                tags = [t.strip() for t in tags.split(",") if t.strip()]
            docs.append(Document(
                path=rel,
                type=str(meta.get("type", "")).strip(),
                title=self._title_from(rel, meta, body),
                tags=[str(t) for t in tags],
                summary=self._summary_from(meta, body),
                body=body,
                meta=meta,
            ))
        return docs

    def index_links(self) -> list[str]:
        index_path = self.root / INDEX_FILE
        if not index_path.exists():
            return []
        links = []
        for target in _LINK.findall(index_path.read_text(encoding="utf-8")):
            if target.startswith(("http://", "https://", "#")):
                continue
            links.append(target.split("#", 1)[0])
        return links

    def validate(self) -> ValidationResult:
        errors: list[str] = []
        warnings: list[str] = []
        if not self.root.exists():
            return ValidationResult(False, [f"vault directory not found: {self.root}"], [])
        index = self.root / INDEX_FILE
        if not index.exists():
            errors.append("missing index.md: OKF requires a single entry point")
        try:
            docs = self.load_documents()
        except frontmatter.FrontmatterError as exc:
            return ValidationResult(False, [str(exc)], [])

        linked = set(self.index_links())
        for doc in docs:
            if not doc.type:
                errors.append(f"{doc.path}: missing required frontmatter field 'type'")
            elif doc.type not in VALID_TYPES:
                errors.append(
                    f"{doc.path}: invalid type '{doc.type}' "
                    f"(expected one of {', '.join(VALID_TYPES)})")
            if doc.path not in linked:
                warnings.append(f"{doc.path}: not referenced from index.md")
        return ValidationResult(not errors, errors, warnings)