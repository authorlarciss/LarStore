"""Порт хранилища: то, чем пользуются клиенты.

Методы `async` — конвенция экосистемы; реализация может быть синхронной
внутри. Порт не знает ни про файлы, ни про SQLite: это дело `delta`.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from larstore.psi.contracts.alpha import (
    ClientId,
    Kind,
    Lease,
    LogRecord,
    Problem,
    Session,
    SessionId,
    StoreConfig,
)


class IStore(Protocol):
    """Хранилище сессий."""

    async def setup(self, *, now: datetime, store_id: str | None = None) -> StoreConfig: ...

    def config(self) -> StoreConfig: ...

    async def create_session(self, session: Session) -> LogRecord: ...

    async def sessions(self) -> tuple[Session, ...]: ...

    async def session(self, session_id: SessionId) -> Session: ...

    async def append(
        self,
        session_id: SessionId,
        kind: Kind,
        payload: dict[str, Any],
        *,
        at: datetime,
    ) -> LogRecord: ...

    async def read(self, session_id: SessionId) -> tuple[LogRecord, ...]: ...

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
    ) -> Lease: ...

    def lease(self, session_id: SessionId) -> Lease | None: ...

    async def heartbeat(
        self, session_id: SessionId, *, client_id: ClientId, now: datetime
    ) -> Lease: ...

    async def release(
        self, session_id: SessionId, *, client_id: ClientId, now: datetime
    ) -> None: ...

    async def verify_session(
        self,
        session_id: SessionId,
        *,
        context: str | None = None,
        now: datetime | None = None,
    ) -> tuple[Problem, ...]: ...

    def rebuild_index(self) -> int: ...


class IStoreFactory(Protocol):
    """Создание хранилища по корню каталога."""

    def __call__(self, root: Path) -> IStore: ...
