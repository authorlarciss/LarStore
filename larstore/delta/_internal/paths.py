"""Раскладка каталогов хранилища (ADR-0011).

Только пути, без ввода-вывода: раскладка — часть публичного контракта формата,
и её нельзя прятать внутрь конкретного хранилища.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

#: Имя каталога по умолчанию внутри `$LAR_HOME`.
SESSIONS_DIRNAME = "sessions"
LOG_FILENAME = "log.jsonl"
MANIFEST_FILENAME = "session.toml"
ARTIFACTS_DIRNAME = "artifacts"
LEASE_FILENAME = "lease.json"
STORE_FILENAME = "store.toml"
INDEX_FILENAME = "index.sqlite3"


@dataclass(frozen=True, slots=True)
class Layout:
    """Пути хранилища относительно корня."""

    root: Path

    @property
    def store_file(self) -> Path:
        return self.root / STORE_FILENAME

    @property
    def sessions_dir(self) -> Path:
        return self.root / SESSIONS_DIRNAME

    @property
    def index_file(self) -> Path:
        return self.root / INDEX_FILENAME

    def session_dir(self, session_id: str) -> Path:
        return self.sessions_dir / session_id

    def log_file(self, session_id: str) -> Path:
        return self.session_dir(session_id) / LOG_FILENAME

    def manifest_file(self, session_id: str) -> Path:
        return self.session_dir(session_id) / MANIFEST_FILENAME

    def artifacts_dir(self, session_id: str) -> Path:
        return self.session_dir(session_id) / ARTIFACTS_DIRNAME

    def lease_file(self, session_id: str) -> Path:
        return self.session_dir(session_id) / LEASE_FILENAME
