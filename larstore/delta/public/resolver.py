"""Фабрики `delta`: единственное место, где `public` знает про `_internal`."""

from __future__ import annotations

from pathlib import Path

from larstore.delta.public.interfaces import IIndex, IStore, ISummaries


def open_store(root: Path) -> IStore:
    """Открыть файловое хранилище в каталоге `root` (ленивый импорт)."""
    from larstore.delta._internal.store import FileStore

    return FileStore(root)


def open_index(root: Path) -> IIndex:
    """Открыть индекс того же хранилища."""
    from larstore.delta._internal.store import FileStore

    return FileStore(root)


def open_summaries(root: Path) -> ISummaries:
    """Открыть склад выжимок диапазона."""
    from larstore.delta._internal.summaries import FileSummaries

    return FileSummaries(root)


__all__ = ["open_index", "open_store", "open_summaries"]
