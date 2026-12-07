"""Выжимка агента и сборка контекста: окно, позиции, подмена текста."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from larstore.alpha import public as alpha
from larstore.beta.public import (
    acquire,
    add_pin,
    add_turn,
    build_context,
    verify,
    write_summary,
)
from larstore.delta._internal.store import FileStore
from larstore.delta.public.errors import LeaseMismatchError

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
S1 = alpha.SessionId("s_1")
CLIENT = alpha.ClientId("c_1")


async def make_store(tmp_path: Path, mode: str = "dynamic") -> FileStore:
    store = FileStore(tmp_path)
    await store.setup(now=NOW)
    await store.create_session(
        alpha.Session(
            id=S1,
            role="work",
            cwd="/tmp/p",
            context_mode=alpha.ContextMode(mode),
            created_at=NOW,
        )
    )
    await acquire(store, S1, client_id=CLIENT, host="laptop", pid=1, now=NOW, ttl_seconds=600)
    return store


async def dialog(store: FileStore) -> list[alpha.Turn]:
    user = await add_turn(
        store, S1, "Сделай отчёт без таблиц", author=alpha.TurnAuthor.USER, now=NOW
    )
    agent = await add_turn(
        store,
        S1,
        "Готово: отчёт в artifacts/report.md, длинный хвост с деталями",
        author=alpha.TurnAuthor.AGENT,
        now=NOW + timedelta(seconds=30),
        parent_id=user.id,
        frame_id="ctx-1@aaa",
    )
    return [user, agent]


async def test_summary_replaces_fallback(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    _, agent = await dialog(store)
    dyn = await write_summary(
        store, S1, at_turn=agent.id, text="Отчёт готов", client_id="c_1", now=NOW
    )
    assert dyn.author is alpha.DynAuthor.AGENT
    assert dyn.supersedes is not None
    assert verify(await store.session(S1), await store.read(S1)) == ()


async def test_summary_requires_lease(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    _, agent = await dialog(store)
    with pytest.raises(LeaseMismatchError):
        await write_summary(store, S1, at_turn=agent.id, text="x", client_id="c_other", now=NOW)


async def test_summary_limits_and_unknown_turn(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    _, agent = await dialog(store)
    with pytest.raises(ValueError):
        await write_summary(store, S1, at_turn=agent.id, text="   ", client_id="c_1", now=NOW)
    with pytest.raises(ValueError):
        await write_summary(store, S1, at_turn=agent.id, text="я" * 900, client_id="c_1", now=NOW)
    with pytest.raises(KeyError):
        await write_summary(
            store,
            S1,
            at_turn=alpha.TurnId("t_nope"),
            text="x",
            client_id="c_1",
            now=NOW,
        )


async def test_static_session_has_no_summaries(tmp_path: Path) -> None:
    store = await make_store(tmp_path, mode="static")
    _, agent = await dialog(store)
    with pytest.raises(ValueError):
        await write_summary(store, S1, at_turn=agent.id, text="x", client_id="c_1", now=NOW)


async def test_build_context_uses_summary_for_agent_turns(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    user, agent = await dialog(store)
    await write_summary(store, S1, at_turn=agent.id, text="Отчёт готов", client_id="c_1", now=NOW)
    assembled = await build_context(store, S1, task="добавь риски")
    assert "[1u] Сделай отчёт без таблиц" in assembled.prompt
    assert "[2a] Отчёт готов" in assembled.prompt
    assert "длинный хвост" not in assembled.prompt
    assert assembled.prompt.index("## pins") < assembled.prompt.index("## task")


async def test_window_keeps_only_tail(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    await dialog(store)
    assembled = await build_context(store, S1, task="x", window=1)
    assert "[1u]" not in assembled.prompt
    assert "[2a]" in assembled.prompt


async def test_static_mode_renders_verbatim(tmp_path: Path) -> None:
    store = await make_store(tmp_path, mode="static")
    await dialog(store)
    assembled = await build_context(store, S1, task="x")
    assert "длинный хвост" in assembled.prompt


async def test_pins_change_frame_id(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    await dialog(store)
    first = await build_context(store, S1, task="x")
    await add_pin(store, S1, "без таблиц", client_id=CLIENT, now=NOW)
    second = await build_context(store, S1, task="x")
    assert first.frame_id != second.frame_id
    assert "без таблиц" in second.prompt
