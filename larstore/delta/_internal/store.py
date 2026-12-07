"""Файловое хранилище: `store.toml`, манифесты сессий, лог, индекс.

Публичные методы `async` (конвенция экосистемы), внутри — синхронный
файловый ввод-вывод без `await`: блокировка минимальна, а клиенту не нужно
думать о потоке.
"""

from __future__ import annotations

import json
import sqlite3
import tomllib
from datetime import datetime
from pathlib import Path
from typing import Any

from larstore.delta._internal.lease import (
    create_exclusive,
    read_lease,
    remove_lease,
    replace_lease,
)
from larstore.delta._internal.log import append_record, read_records
from larstore.delta._internal.paths import Layout
from larstore.delta.public.errors import (
    SessionExistsError,
    StoreNotInitializedError,
    UnknownSessionError,
)
from larstore.delta.public.payloads import session_payload
from larstore.psi.contracts.alpha import (
    STORE_SCHEMA_VERSION,
    Kind,
    Lease,
    LogRecord,
    Session,
    SessionId,
    StoreConfig,
    StoreId,
)


def _toml_value(value: object) -> str:
    if value is None:
        raise ValueError("null невыразим в TOML: поле нужно опустить")
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)


def _write_manifest(path: Path, session: Session) -> None:
    lines = [
        f"id = {_toml_value(str(session.id))}",
        f"role = {_toml_value(session.role)}",
        f"cwd = {_toml_value(session.cwd)}",
        f"context_mode = {_toml_value(str(session.context_mode))}",
        f"created_at = {_toml_value(session.created_at.isoformat())}",
    ]
    if session.project is not None:
        lines.append(f"project = {_toml_value(session.project)}")
    if session.parent_session is not None:
        lines.append(f"parent_session = {_toml_value(str(session.parent_session))}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _read_manifest(path: Path) -> Session:
    data: dict[str, Any] = tomllib.loads(path.read_text(encoding="utf-8"))
    return Session.model_validate(data)


def _write_store_config(path: Path, config: StoreConfig) -> None:
    lines = [
        f"id = {_toml_value(str(config.id))}",
        f"schema_version = {_toml_value(config.schema_version)}",
        f"created_at = {_toml_value(config.created_at.isoformat())}",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _read_store_config(path: Path) -> StoreConfig:
    data: dict[str, Any] = tomllib.loads(path.read_text(encoding="utf-8"))
    return StoreConfig.model_validate(data)


class FileStore:
    """Хранилище на файлах: истина — каталог сессий, индекс пересобираем."""

    def __init__(self, root: Path) -> None:
        self._layout = Layout(root=root)

    # ---------------------------------------------------------------- setup

    async def setup(self, *, now: datetime, store_id: str | None = None) -> StoreConfig:
        """Создать хранилище, если его нет. Идемпотентно."""
        layout = self._layout
        layout.root.mkdir(parents=True, exist_ok=True)
        layout.sessions_dir.mkdir(parents=True, exist_ok=True)
        if layout.store_file.exists():
            return _read_store_config(layout.store_file)
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware")
        config = StoreConfig(
            id=StoreId(store_id or f"st_{now.timestamp():.0f}"),
            schema_version=STORE_SCHEMA_VERSION,
            created_at=now,
        )
        _write_store_config(layout.store_file, config)
        return config

    def config(self) -> StoreConfig:
        """Манифест хранилища."""
        if not self._layout.store_file.exists():
            raise StoreNotInitializedError(str(self._layout.store_file))
        return _read_store_config(self._layout.store_file)

    # ------------------------------------------------------------- сессии

    async def create_session(self, session: Session) -> LogRecord:
        """Создать сессию: манифест + запись `session_created`."""
        directory = self._layout.session_dir(str(session.id))
        if directory.exists():
            raise SessionExistsError(str(session.id))
        directory.mkdir(parents=True)
        self._layout.artifacts_dir(str(session.id)).mkdir()
        _write_manifest(self._layout.manifest_file(str(session.id)), session)
        return await self.append(
            session.id,
            Kind.SESSION_CREATED,
            session_payload(session),
            at=session.created_at,
        )

    async def sessions(self) -> tuple[Session, ...]:
        """Все сессии хранилища, по дате создания."""
        layout = self._layout
        if not layout.sessions_dir.exists():
            return ()
        found: list[Session] = []
        for directory in sorted(layout.sessions_dir.iterdir()):
            manifest = directory / "session.toml"
            if manifest.exists():
                found.append(_read_manifest(manifest))
        found.sort(key=lambda item: item.created_at)
        return tuple(found)

    async def session(self, session_id: SessionId) -> Session:
        """Манифест одной сессии."""
        manifest = self._layout.manifest_file(str(session_id))
        if not manifest.exists():
            raise UnknownSessionError(str(session_id))
        return _read_manifest(manifest)

    # ---------------------------------------------------------------- лог

    async def append(
        self,
        session_id: SessionId,
        kind: Kind,
        payload: dict[str, Any],
        *,
        at: datetime,
    ) -> LogRecord:
        """Дописать запись в лог, продолжив нумерацию."""
        if not self._layout.session_dir(str(session_id)).exists():
            raise UnknownSessionError(str(session_id))
        record = LogRecord(
            seq=self._next_seq(session_id),
            at=at,
            kind=kind,
            payload=payload,
        )
        append_record(self._layout.log_file(str(session_id)), record)
        return record

    def _next_seq(self, session_id: SessionId) -> int:
        records = read_records(self._layout.log_file(str(session_id)))
        return records[-1].seq + 1 if records else 1

    async def read(self, session_id: SessionId) -> tuple[LogRecord, ...]:
        """Все записи лога сессии."""
        if not self._layout.session_dir(str(session_id)).exists():
            raise UnknownSessionError(str(session_id))
        return read_records(self._layout.log_file(str(session_id)))

    def _require_session(self, session_id: SessionId) -> None:
        if not self._layout.session_dir(str(session_id)).exists():
            raise UnknownSessionError(str(session_id))

    # --------------------------------------------------------------- lease

    def lease(self, session_id: SessionId) -> Lease | None:
        """Текущий захват, если есть."""
        raw = read_lease(self._layout.lease_file(str(session_id)))
        return Lease.model_validate(raw) if raw is not None else None

    def put_lease(self, session_id: SessionId, lease: Lease, *, exclusive: bool) -> bool:
        """Записать захват. `exclusive` — только если файла нет; `False` — занято."""
        path = self._layout.lease_file(str(session_id))
        data = lease.model_dump(mode="json")
        if exclusive:
            return create_exclusive(path, data)
        replace_lease(path, data)
        return True

    def drop_lease(self, session_id: SessionId) -> None:
        """Снять файл захвата, если он есть."""
        remove_lease(self._layout.lease_file(str(session_id)))

    def records(self, session_id: SessionId) -> int | None:
        """Сколько записей сессии видит индекс; `None` — индекса нет."""
        path = self._layout.index_file
        if not path.exists():
            return None
        connection = sqlite3.connect(path)
        try:
            row = connection.execute(
                "select count(*) from records where session_id = ?", (str(session_id),)
            ).fetchone()
        finally:
            connection.close()
        return int(row[0]) if row is not None else 0

    # -------------------------------------------------------------- индекс

    def rebuild(self) -> int:
        """Пересобрать SQLite-индекс из манифестов и логов. Возвращает число сессий."""
        layout = self._layout
        path = layout.index_file
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path)
        try:
            with connection:
                connection.execute("drop table if exists records")
                connection.execute("drop table if exists sessions")
                connection.execute(
                    "create table sessions (id text primary key, role text, cwd text,"
                    " created_at text, context_mode text)"
                )
                connection.execute(
                    "create table records (session_id text, seq integer, kind text,"
                    " at text, primary key (session_id, seq))"
                )
                count = 0
                for session in sorted(layout.sessions_dir.iterdir()):
                    manifest = session / "session.toml"
                    if not manifest.exists():
                        continue
                    meta = _read_manifest(manifest)
                    connection.execute(
                        "insert into sessions values (?, ?, ?, ?, ?)",
                        (
                            str(meta.id),
                            meta.role,
                            meta.cwd,
                            meta.created_at.isoformat(),
                            str(meta.context_mode),
                        ),
                    )
                    for record in read_records(session / "log.jsonl"):
                        connection.execute(
                            "insert into records values (?, ?, ?, ?)",
                            (str(meta.id), record.seq, str(record.kind), record.at.isoformat()),
                        )
                    count += 1
        finally:
            connection.close()
        return count


__all__ = ["FileStore"]
