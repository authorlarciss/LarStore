"""Файловое хранилище: `store.toml`, манифесты сессий, лог, индекс.

Публичные методы `async` (конвенция экосистемы), внутри — синхронный
файловый ввод-вывод без `await`: блокировка минимальна, а клиенту не нужно
думать о потоке.
"""

from __future__ import annotations

import json
import sqlite3
import tomllib
from datetime import UTC, datetime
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
    LeaseMismatchError,
    SessionBusyError,
    SessionExistsError,
    StoreNotInitializedError,
    UnknownSessionError,
)
from larstore.psi.contracts.alpha import (
    STORE_SCHEMA_VERSION,
    ClientId,
    Kind,
    Lease,
    LogRecord,
    Problem,
    ProblemKind,
    Session,
    SessionId,
    StoreConfig,
    StoreId,
)
from larstore.psi.contracts.beta import verify as verify_records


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
        payload: dict[str, Any] = {
            "role": session.role,
            "cwd": session.cwd,
            "context_mode": str(session.context_mode),
            "project": session.project,
            "parent_session": (
                str(session.parent_session) if session.parent_session is not None else None
            ),
        }
        return await self.append(session.id, Kind.SESSION_CREATED, payload, at=session.created_at)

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

    async def acquire(
        self,
        session_id: SessionId,
        *,
        client_id: ClientId,
        host: str,
        pid: int,
        now: datetime,
        ttl_seconds: int = 300,
        force: bool = False,
    ) -> Lease:
        """Явный захват права записи (ADR-0012)."""
        self._require_session(session_id)
        path = self._layout.lease_file(str(session_id))
        current = self._lease(session_id)
        previous: ClientId | None = None
        if current is not None:
            if not (force or _expired(current, now)):
                raise SessionBusyError(current)
            previous = current.client_id
        lease = Lease(
            client_id=client_id,
            host=host,
            pid=pid,
            acquired_at=now,
            heartbeat_at=now,
            ttl_seconds=ttl_seconds,
        )
        data = lease.model_dump(mode="json")
        if current is None:
            if not create_exclusive(path, data):
                existing = self._lease(session_id)
                if existing is None:  # гонка: файл исчез между проверками
                    raise SessionBusyError(lease) from None
                raise SessionBusyError(existing) from None
            event = "acquired"
        else:
            replace_lease(path, data)
            event = "taken_over"
        await self.append(
            session_id,
            Kind.LEASE,
            {
                "lease_event": event,
                "client_id": str(client_id),
                "previous_client_id": str(previous) if previous is not None else None,
            },
            at=now,
        )
        return lease

    def lease(self, session_id: SessionId) -> Lease | None:
        """Текущий захват, если есть."""
        return self._lease(session_id)

    async def heartbeat(
        self, session_id: SessionId, *, client_id: ClientId, now: datetime
    ) -> Lease:
        """Продлить захват; чужой не продлеваем."""
        lease = self._lease(session_id)
        if lease is None:
            raise LeaseMismatchError("no active lease")
        if lease.client_id != client_id:
            raise LeaseMismatchError(f"lease belongs to {lease.client_id}")
        renewed = lease.model_copy(update={"heartbeat_at": now})
        replace_lease(self._layout.lease_file(str(session_id)), renewed.model_dump(mode="json"))
        await self.append(
            session_id,
            Kind.LEASE,
            {"lease_event": "heartbeat", "client_id": str(client_id), "previous_client_id": None},
            at=now,
        )
        return renewed

    async def release(self, session_id: SessionId, *, client_id: ClientId, now: datetime) -> None:
        """Снять захват; чужой не снимаем."""
        lease = self._lease(session_id)
        if lease is None:
            return
        if lease.client_id != client_id:
            raise LeaseMismatchError(f"lease belongs to {lease.client_id}")
        remove_lease(self._layout.lease_file(str(session_id)))
        await self.append(
            session_id,
            Kind.LEASE,
            {"lease_event": "released", "client_id": str(client_id), "previous_client_id": None},
            at=now,
        )

    def _lease(self, session_id: SessionId) -> Lease | None:
        raw = read_lease(self._layout.lease_file(str(session_id)))
        return Lease.model_validate(raw) if raw is not None else None

    # -------------------------------------------------------------- verify

    async def verify_session(
        self,
        session_id: SessionId,
        *,
        context: str | None = None,
        now: datetime | None = None,
    ) -> tuple[Problem, ...]:
        """Содержимое лога + сверка индекса + состояние lease (ADR-0013)."""
        session = await self.session(session_id)
        records = await self.read(session_id)
        problems = list(verify_records(session, records, context=context))
        problems.extend(self._check_index(session, len(records)))
        lease = self._lease(session_id)
        moment = now or datetime.now(UTC)
        if lease is not None and _expired(lease, moment):
            problems.append(
                Problem(
                    kind=ProblemKind.STALE_LEASE,
                    detail=f"{lease.client_id} since {lease.acquired_at.isoformat()}",
                )
            )
        return tuple(problems)

    def _check_index(self, session: Session, expected: int) -> list[Problem]:
        """Совпадение индекса с логом; отсутствие индекса — не дефект."""
        path = self._layout.index_file
        if not path.exists():
            return []
        connection = sqlite3.connect(path)
        try:
            row = connection.execute(
                "select count(*) from records where session_id = ?", (str(session.id),)
            ).fetchone()
        finally:
            connection.close()
        actual = int(row[0]) if row is not None else 0
        if actual != expected:
            return [
                Problem(
                    kind=ProblemKind.INDEX_MISMATCH,
                    detail=f"{session.id}: в логе {expected}, в индексе {actual}",
                )
            ]
        return []

    # -------------------------------------------------------------- индекс

    def rebuild_index(self) -> int:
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


def _expired(lease: Lease, now: datetime) -> bool:
    """Протух ли захват: heartbeat + ttl < now."""
    return (now - lease.heartbeat_at).total_seconds() > lease.ttl_seconds


__all__ = ["FileStore"]
