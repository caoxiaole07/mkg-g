"""Path/config resolution for the mkg knowledge base."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_VAULT = "vault"
DEFAULT_STATE = ".mkg"


@dataclass(frozen=True)
class Config:
    root: Path
    vault: Path
    state: Path
    db: Path

    @property
    def manifest(self) -> Path:
        return self.state / "manifest.json"

    @property
    def wiki(self) -> Path:
        return self.vault / "_wiki"


def resolve_config(root: str | os.PathLike | None = None,
                   vault: str | os.PathLike | None = None,
                   db: str | os.PathLike | None = None) -> Config:
    base = Path(root) if root else Path(os.environ.get("MKG_HOME", os.getcwd()))
    base = base.resolve()
    vault_path = Path(vault) if vault else base / DEFAULT_VAULT
    if not vault_path.is_absolute():
        vault_path = base / vault_path
    state = base / DEFAULT_STATE
    db_path = Path(db) if db else state / "index.db"
    if not db_path.is_absolute():
        db_path = base / db_path
    return Config(root=base, vault=vault_path.resolve(), state=state.resolve(),
                  db=db_path.resolve())