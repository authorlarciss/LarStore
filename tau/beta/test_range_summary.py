"""Выжимка диапазона и вставка привязок в контекст."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from larstore.alpha import public as alpha
from larstore.beta.public import (
    acquire,
    add_turn,
    attach_summary,
    build_context,
    make_range_summary,
)
from larstore.delta._internal.store import FileStore
from larstore.delta._internal.summaries import FileSummaries
from larstore.delta.public.errors import LeaseMismatchError

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
S1 = alpha.SessionId("s_1")
S2 = alpha.SessionId("s_2")
CLIENT = alpha.ClientId("c_1")


async def make_session(store: FileStore, session_id: alpha.SessionId = S1) -> None:
    await store.setup(now=NOW)
    await store.create_session(
        alpha.Session(id=session_id, role="work", cwd="/tmp/p", created_at=NOW)
    )
    await acquire(store, session_id, client_id=CLIENT, host="h", pid=1, now=NOW)


async def dialog(store: FileStore, session_id: alpha.SessionId = S1) -> list[alpha.Turn]:
    user = await add_turn(
        store, session_id, "Сделай отчёт без таблиц", author=alpha.TurnAuthor.USER, now=NOW
    )
    agent = await add_turn(
        store,
        session_id,
        "Готово: отчёт в artifacts/report.md",
        author=alpha.TurnAuthor.AGENT,
        now=NOW + timedelta(seconds=10),
        parent_id=user.id,
        frame_id="ctx-1@aaa",
    )
    return [user, agent]


async def fake_runner(prompt: str) -> str:
    assert "Сожми выделенные сообщения" in prompt
    return "  Решили: отчёт без таблиц  "


async def test_range_summary_saved_with_snapshot(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    summaries = FileSummaries(tmp_path)
    await make_session(store)
    turns = await dialog(store)

    summary, prompt = await make_range_summary(
        store,
        summaries,
        S1,
        turns=[turn.id for turn in turns],
        runner=fake_runner,
        client_id="c_1",
        now=NOW,
        ratio=0.3,
    )
    assert summary is not None
    assert summary.text == "Решили: отчёт без таблиц"
    assert summary.turns == (turns[0].id, turns[1].id)
    assert summary.snapshot.context_mode is alpha.ContextMode.DYNAMIC
    assert summary.snapshot.frame_id is not None
    assert summary.snapshot.frame_id.startswith("ctx-1@")
    assert "примерно 30%" in prompt
    # в историю ничего не попало
    kinds = [record.kind for record in await store.read(S1)]
    assert alpha.Kind.DYN in kinds
    assert (await summaries.get(summary.id)).text == summary.text


async def test_range_summary_dry_run_saves_nothing(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    summaries = FileSummaries(tmp_path)
    await make_session(store)
    turns = await dialog(store)
    summary, prompt = await make_range_summary(
        store, summaries, S1, turns=[turns[0].id], runner=None, client_id="c_1", now=NOW
    )
    assert summary is None
    assert "## history" in prompt
    assert await summaries.list() == ()


async def test_range_summary_requires_lease_and_known_turns(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    summaries = FileSummaries(tmp_path)
    await make_session(store)
    turns = await dialog(store)
    with pytest.raises(LeaseMismatchError):
        await make_range_summary(
            store, summaries, S1, turns=[turns[0].id], runner=None, client_id="c_x", now=NOW
        )
    with pytest.raises(ValueError):
        await make_range_summary(
            store, summaries, S1, turns=[], runner=None, client_id="c_1", now=NOW
        )
    with pytest.raises(KeyError):
        await make_range_summary(
            store,
            summaries,
            S1,
            turns=[alpha.TurnId("t_nope")],
            runner=None,
            client_id="c_1",
            now=NOW,
        )


async def test_attached_summary_is_rendered_before_turn(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    summaries = FileSummaries(tmp_path)
    await make_session(store)
    turns = await dialog(store)
    summary, _ = await make_range_summary(
        store,
        summaries,
        S1,
        turns=[turns[0].id],
        runner=fake_runner,
        client_id="c_1",
        now=NOW,
        ratio=0.3,
    )
    assert summary is not None
    await attach_summary(
        store,
        S1,
        summary.id,
        before_turn=turns[0].id,
        client_id="c_1",
        now=NOW + timedelta(seconds=5),
    )

    with_attachment = await build_context(store, S1, task="дальше", summaries=summaries)
    assert f"--- выжимка {summary.id}" in with_attachment.prompt
    assert "из s_1, сжатие 30%" in with_attachment.prompt
    assert with_attachment.prompt.index("--- выжимка") < with_attachment.prompt.index("[1u]")

    without = await build_context(store, S1, task="дальше")
    assert "--- выжимка" not in without.prompt


async def test_summary_transfers_between_sessions(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    summaries = FileSummaries(tmp_path)
    await make_session(store)
    turns = await dialog(store)
    summary, _ = await make_range_summary(
        store,
        summaries,
        S1,
        turns=[turns[0].id, turns[1].id],
        runner=fake_runner,
        client_id="c_1",
        now=NOW,
    )
    assert summary is not None

    await make_session(store, S2)
    target = await add_turn(
        store, S2, "продолжаем в новой сессии", author=alpha.TurnAuthor.USER, now=NOW
    )
    await attach_summary(store, S2, summary.id, before_turn=target.id, client_id="c_1", now=NOW)
    assembled = await build_context(store, S2, task="x", summaries=summaries)
    assert "Решили: отчёт без таблиц" in assembled.prompt
