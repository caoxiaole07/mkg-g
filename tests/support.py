"""Shared test helpers: temp vaults, temp databases, compiled example vault."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_VAULT = REPO_ROOT / "examples" / "vault"
QUESTIONS = REPO_ROOT / "benchmarks" / "questions.jsonl"


class TempWorkspace:
    """A temporary directory holding a db path and optional vault root."""

    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.db_path = str(self.root / "mkg.db")

    def cleanup(self) -> None:
        self._tmp.cleanup()

    def copy_example_vault(self, name: str = "vault") -> Path:
        import shutil

        target = self.root / name
        shutil.copytree(EXAMPLE_VAULT, target)
        return target

    def write_doc(self, vault: Path, rel_path: str, content: str) -> Path:
        path = vault / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path


def read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()
