"""Краевые случаи лога и версий схемы: порча, «будущее», невыразимые поля."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from larstore.alpha import public as alpha
from larstore.delta._internal.log import append_record, iter_records
from larstore.delta._internal.store import FileStore

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


def test_record_rejects_schema_from_future() -> None:
    with pytest.raises(ValidationError):
        alpha.LogRecord(seq=1, at=NOW, kind=alpha.Kind.PIN, payload={}, **{"schema": 99})


def test_store_config_rejects_schema_from_future() -> None:
    with pytest.raises(ValidationError):
        alpha.StoreConfig(
            id=alpha.StoreId("st_1"), schema_version=alpha.STORE_SCHEMA_VERSION + 1, created_at=NOW
        )


def test_corrupt_line_in_the_middle_is_an_error(tmp_path: Path) -> None:
    log = tmp_path / "log.jsonl"
    good = alpha.LogRecord(seq=1, at=NOW, kind=alpha.Kind.PIN, payload={"text": "x"})
    append_record(log, good)
    with log.open("a", encoding="utf-8") as handle:
        handle.write("{oops\n")
    append_record(log, alpha.LogRecord(seq=3, at=NOW, kind=alpha.Kind.PIN, payload={"text": "y"}))
    with pytest.raises(RuntimeError):
        tuple(iter_records(log))


def test_missing_log_reads_as_empty(tmp_path: Path) -> None:
    assert tuple(iter_records(tmp_path / "absent.jsonl")) == ()


async def test_session_manifest_survives_optional_fields(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    await store.setup(now=NOW)
    session = alpha.Session(
        id=alpha.SessionId("s_9"),
        role="work",
        cwd="/tmp/p",
        project="larstore",
        parent_session=alpha.SessionId("s_8"),
        created_at=NOW,
    )
    await store.create_session(session)
    restored = await store.session(alpha.SessionId("s_9"))
    assert restored.project == "larstore"
    assert str(restored.parent_session) == "s_8"
