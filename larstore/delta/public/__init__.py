"""Публичный API модуля delta: порты, фабрики и типы ошибок."""

from __future__ import annotations

from larstore.delta.public.errors import LeaseMismatchError as LeaseMismatchError
from larstore.delta.public.errors import SessionBusyError as SessionBusyError
from larstore.delta.public.errors import SessionExistsError as SessionExistsError
from larstore.delta.public.errors import StoreNotInitializedError as StoreNotInitializedError
from larstore.delta.public.errors import UnknownSessionError as UnknownSessionError
from larstore.delta.public.interfaces import IStore as IStore
from larstore.delta.public.interfaces import IStoreFactory as IStoreFactory
from larstore.delta.public.resolver import open_store as open_store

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
