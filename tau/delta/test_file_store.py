"""Файловое хранилище: раскладка, append-only лог, пересборка индекса."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from larstore.alpha import public as alpha
from larstore.delta._internal.store import FileStore
from larstore.delta.public.errors import (
    SessionExistsError,
    StoreNotInitializedError,
    UnknownSessionError,
)
from larstore.delta.public.resolver import open_store

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
S1 = alpha.SessionId("s_1")


def make_session(**overrides: Any) -> alpha.Session:
    data: dict[str, Any] = {"id": S1, "role": "work", "cwd": "/tmp/project", "created_at": NOW}
    data.update(overrides)
    return alpha.Session(**data)


async def test_setup_is_idempotent(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    with pytest.raises(StoreNotInitializedError):
        store.config()
    first = await store.setup(now=NOW, store_id="st_test")
    second = await store.setup(now=NOW)
    assert first == second
    assert first.schema_version == alpha.STORE_SCHEMA_VERSION
    assert store.config().id == "st_test"


async def test_create_session_writes_manifest_and_first_record(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    await store.setup(now=NOW)
    record = await store.create_session(make_session())
    assert record.seq == 1
    assert record.kind is alpha.Kind.SESSION_CREATED
    assert record.payload["cwd"] == "/tmp/project"
    manifest = (tmp_path / "sessions" / "s_1" / "session.toml").read_text(encoding="utf-8")
    assert 'role = "work"' in manifest
    with pytest.raises(SessionExistsError):
        await store.create_session(make_session())


async def test_append_continues_sequence_and_read_returns_order(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    await store.setup(now=NOW)
    await store.create_session(make_session())
    second = await store.append(S1, alpha.Kind.PIN, {"text": "правило"}, at=NOW)
    third = await store.append(S1, alpha.Kind.EFFECT, {"path": "a.py"}, at=NOW)
    assert (second.seq, third.seq) == (2, 3)
    records = await store.read(S1)
    assert [item.seq for item in records] == [1, 2, 3]
    assert records[1].payload == {"text": "правило"}


async def test_unknown_session_is_an_error(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    await store.setup(now=NOW)
    with pytest.raises(UnknownSessionError):
        await store.read(S1)


async def test_sessions_lists_manifests(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    await store.setup(now=NOW)
    await store.create_session(make_session())
    await store.create_session(make_session(id=alpha.SessionId("s_2"), role="chat"))
    listed = await store.sessions()
    assert [str(item.id) for item in listed] == ["s_1", "s_2"]


async def test_rebuild_index_matches_log(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    await store.setup(now=NOW)
    await store.create_session(make_session())
    await store.append(S1, alpha.Kind.PIN, {"text": "правило"}, at=NOW)
    assert store.rebuild_index() == 1
    connection = sqlite3.connect(tmp_path / "index.sqlite3")
    try:
        rows = connection.execute("select count(*) from records").fetchone()
    finally:
        connection.close()
    assert rows is not None
    assert rows[0] == 2


async def test_truncated_last_line_is_ignored(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    await store.setup(now=NOW)
    await store.create_session(make_session())
    log = tmp_path / "sessions" / "s_1" / "log.jsonl"
    with log.open("a", encoding="utf-8") as handle:
        handle.write('{"schema": 1, "seq": 2, "at": "2026-12-07T12:00:00Z", "ki')
    records = await store.read(S1)
    assert [item.seq for item in records] == [1]


def test_factory_returns_port() -> None:
    store = open_store(Path("/tmp/larstore-test"))
    assert hasattr(store, "create_session")
