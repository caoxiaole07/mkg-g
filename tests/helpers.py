from __future__ import annotations

import tempfile
from contextlib import contextmanager
from pathlib import Path

from mkg.compiler import Compiler
from mkg.config import resolve_config
from mkg.frontmatter import dump
from mkg.store import SQLiteStore


@contextmanager
def temp_kb():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        config = resolve_config(root=root)
        config.vault.mkdir(parents=True, exist_ok=True)
        (config.vault / "index.md").write_text(
            "---\ntype: reference\ntitle: Index\n---\n# Index\n", encoding="utf-8")
        yield config


def write_doc(config, rel_path: str, title: str, doc_type: str, tags: list[str],
              body: str) -> Path:
    path = config.vault / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {"type": doc_type, "title": title, "tags": tags,
            "summary": body[:80].replace("\n", " ")}
    path.write_text(dump(meta) + "\n# " + title + "\n\n" + body + "\n", encoding="utf-8")
    return path


def compile_kb(config):
    with SQLiteStore(config.db) as store:
        return Compiler(config, store).compile()