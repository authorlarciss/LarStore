"""Порты хранилища: то, чем пользуются клиенты.

`IStore` — данные сессий и лог. `IIndex` — производный индекс, который можно
пересобрать: клиенту он нужен только для сверки, а не для чтения истории.
Методы `async` — конвенция экосистемы; реализация может быть синхронной внутри.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from larstore.psi.contracts.alpha import (
    Kind,
    Lease,
    LogRecord,
    Session,
    SessionId,
    StoreConfig,
    Summary,
    SummaryId,
)


class IStore(Protocol):
    """Хранилище сессий: манифесты, лог, примитивы захвата."""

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

    def lease(self, session_id: SessionId) -> Lease | None: ...

    def put_lease(self, session_id: SessionId, lease: Lease, *, exclusive: bool) -> bool:
        """Записать захват; при `exclusive` вернуть `False`, если уже занято."""
        ...

    def drop_lease(self, session_id: SessionId) -> None: ...


class IIndex(Protocol):
    """Производный индекс: пересобираем и сверяем, но не читаем историю."""

    def records(self, session_id: SessionId) -> int | None:
        """Сколько записей сессии видит индекс; `None` — индекса нет."""
        ...

    def rebuild(self) -> int:
        """Пересобрать индекс из логов; вернуть число сессий."""
        ...


class ISummaries(Protocol):
    """Склад выжимок диапазона: живёт вне сессий (ADR-0017)."""

    async def save(self, summary: Summary) -> None: ...

    async def get(self, summary_id: SummaryId) -> Summary: ...

    async def list(self) -> tuple[Summary, ...]: ...


class IStoreFactory(Protocol):
    """Создание хранилища по корню каталога."""

    def __call__(self, root: Path) -> IStore: ...


class IIndexFactory(Protocol):
    """Создание индекса по корню каталога."""

    def __call__(self, root: Path) -> IIndex: ...
