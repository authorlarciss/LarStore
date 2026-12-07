"""Ошибки хранилища как типы: клиент ловит их, а не разбирает текст."""

from __future__ import annotations

from datetime import datetime

from larstore.psi.contracts.alpha import ClientId, Lease


class StoreNotInitializedError(RuntimeError):
    """`store.toml` отсутствует — сначала `setup()`."""


class SessionExistsError(RuntimeError):
    """Сессия с таким id уже есть."""


class UnknownSessionError(RuntimeError):
    """Сессии нет в хранилище."""


class SessionBusyError(RuntimeError):
    """Сессию ведёт другой клиент (ADR-0012)."""

    def __init__(self, holder: Lease) -> None:
        super().__init__(f"session is held by {holder.client_id} since {holder.acquired_at}")
        self.holder = holder

    @property
    def holder_id(self) -> ClientId:
        """Кто держит сессию."""
        return self.holder.client_id

    @property
    def since(self) -> datetime:
        """Когда захвачена."""
        return self.holder.acquired_at


class LeaseMismatchError(RuntimeError):
    """Lease принадлежит другому клиенту или отсутствует."""


class UnknownSummaryError(RuntimeError):
    """Выжимки нет в складе."""
