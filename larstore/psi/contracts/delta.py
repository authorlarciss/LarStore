"""Контракт delta для внешнего использования (фасад `psi.contracts`).

Порт хранилища и фабрика: клиенты видят только `IStore`/`open_store`, но не
конкретную реализацию.
"""

from __future__ import annotations

from larstore.delta.public import IStore as IStore
from larstore.delta.public import IStoreFactory as IStoreFactory
from larstore.delta.public import open_store as open_store

__all__ = ["IStore", "IStoreFactory", "open_store"]
