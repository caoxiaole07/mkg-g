"""Compile a vault into the SQLite index used by the retrieval layer."""
from __future__ import annotations

import hashlib
import json
import struct
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from compiler.chunker import (
    DEFAULT_MAX_CHARS,
    DEFAULT_OVERLAP_PARAGRAPHS,
    chunk_document,
)
from compiler.embedder import DEFAULT_DIM, EMBEDDER_VERSION, HashingEmbedder
from compiler.wiki import WikiReport, build_wiki
from storage import connect, reset_index, set_meta
from vault.okf import Vault


@dataclass
class CompiledIndex:
    ok: bool
    documents: int
    chunks: int
    dim: int
    fingerprint: str
    embedder_version: str = EMBEDDER_VERSION
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    db_path: str = ""
    wiki: Optional[WikiReport] = None

    def as_dict(self) -> Dict[str, object]:
        return {
            "ok": self.ok,
            "documents": self.documents,
            "chunks": self.chunks,
            "dim": self.dim,
            "fingerprint": self.fingerprint,
            "embedder_version": self.embedder_version,
            "errors": self.errors,
            "warnings": self.warnings,
            "db_path": self.db_path,
            "wiki": self.wiki.as_dict() if self.wiki else None,
        }


def _fingerprint(entries: List[tuple], embedder_version: str, max_chars: int, overlap: int) -> str:
    payload = json.dumps(
        {
            "embedder": embedder_version,
            "max_chars": max_chars,
            "overlap": overlap,
            "documents": entries,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compile_vault(
    vault_root: str,
    db_path: str,
    embedder: Optional[object] = None,
    max_chars: int = DEFAULT_MAX_CHARS,
    overlap_paragraphs: int = DEFAULT_OVERLAP_PARAGRAPHS,
    wiki_root: Optional[str] = "",
    emit_wiki: bool = True,
) -> CompiledIndex:
    """Rebuild the whole index. Compilation is a pure function of the vault."""
    embedder = embedder or HashingEmbedder()
    dim = getattr(embedder, "dim", DEFAULT_DIM)
    version = getattr(embedder, "version", EMBEDDER_VERSION)

    vault = Vault(vault_root)
    report = vault.check()
    documents = vault.load()
    if not report.ok:
        return CompiledIndex(
            ok=False,
            documents=len(documents),
            chunks=0,
            dim=dim,
            fingerprint="",
            embedder_version=version,
            errors=list(report.errors),
            warnings=list(report.warnings),
            db_path=db_path,
        )

    conn = connect(db_path)
    try:
        reset_index(conn)
        fingerprint_entries: List[tuple] = []
        chunk_total = 0
        chunks_by_doc = {}
        for doc in documents:
            chunks = chunk_document(doc, max_chars=max_chars, overlap_paragraphs=overlap_paragraphs)
            chunks_by_doc[doc.path] = chunks
            chunk_total += len(chunks)
            fingerprint_entries.append([doc.path, doc.checksum, len(chunks)])
            conn.execute(
                "INSERT OR REPLACE INTO documents(path, doc_id, type, title, summary, tags, links, checksum, updated)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    doc.path,
                    doc.doc_id,
                    doc.type,
                    doc.title,
                    doc.summary,
                    json.dumps(doc.tags, ensure_ascii=False),
                    json.dumps(doc.links, ensure_ascii=False),
                    doc.checksum,
                    str(doc.meta.get("updated", "")),
                ),
            )
            for chunk in chunks:
                conn.execute(
                    "INSERT OR REPLACE INTO chunks(id, doc_path, ordinal, heading, text, start_line, end_line)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        chunk.id,
                        chunk.doc_path,
                        chunk.ordinal,
                        chunk.heading,
                        chunk.text,
                        chunk.start_line,
                        chunk.end_line,
                    ),
                )
                vector = embedder.embed(chunk.heading + "\n" + chunk.text)
                conn.execute(
                    "INSERT OR REPLACE INTO vectors(chunk_id, dim, data) VALUES (?, ?, ?)",
                    (chunk.id, dim, struct.pack(f"<{dim}f", *vector)),
                )
        fingerprint = _fingerprint(fingerprint_entries, version, max_chars, overlap_paragraphs)
        set_meta(conn, "index_fingerprint", fingerprint)
        set_meta(conn, "embedder_version", version)
        set_meta(conn, "chunk_count", str(chunk_total))
        conn.commit()
    finally:
        conn.close()

    wiki = None
    if emit_wiki and documents:
        wiki = build_wiki(vault_root, documents, chunks_by_doc, root=wiki_root or "")

    return CompiledIndex(
        ok=report.ok,
        documents=len(documents),
        chunks=chunk_total,
        dim=dim,
        fingerprint=fingerprint,
        embedder_version=version,
        errors=list(report.errors),
        warnings=list(report.warnings),
        db_path=db_path,
        wiki=wiki,
    )
