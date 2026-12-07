"""Публичный API модуля delta: реализации портов и фабрики."""

from __future__ import annotations

from larstore.delta.public.interfaces import IStore as IStore
from larstore.delta.public.interfaces import IStoreFactory as IStoreFactory
from larstore.delta.public.resolver import open_store as open_store

__all__ = ["IStore", "IStoreFactory", "open_store"]
