"""Контракт delta для внешнего использования (фасад `psi.contracts`).

Клиенты видят порт, фабрику и типы ошибок, но не конкретную реализацию.
"""

from __future__ import annotations

from larstore.delta.public import IStore as IStore
from larstore.delta.public import IStoreFactory as IStoreFactory
from larstore.delta.public import LeaseMismatchError as LeaseMismatchError
from larstore.delta.public import SessionBusyError as SessionBusyError
from larstore.delta.public import SessionExistsError as SessionExistsError
from larstore.delta.public import StoreNotInitializedError as StoreNotInitializedError
from larstore.delta.public import UnknownSessionError as UnknownSessionError
from larstore.delta.public import open_store as open_store

__all__ = [
    "IStore",
    "IStoreFactory",
    "LeaseMismatchError",
    "SessionBusyError",
    "SessionExistsError",
    "StoreNotInitializedError",
    "UnknownSessionError",
    "open_store",
]
