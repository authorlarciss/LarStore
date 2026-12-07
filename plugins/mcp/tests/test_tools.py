"""Инструменты MCP: содержание от агента, координаты от хранилища."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from larstore_mcp import tools

from larstore.alpha import public as alpha
from larstore.beta.public import acquire
from larstore.psi.contracts.delta import open_store, open_summaries

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
S1 = alpha.SessionId("s_1")


async def make_context(tmp_path: Path, client: str = "agent") -> tools.Context:
    store = open_store(tmp_path)
    await store.setup(now=NOW)
    await store.create_session(alpha.Session(id=S1, role="work", cwd="/tmp/p", created_at=NOW))
    return tools.Context(
        store=store,
        summaries=open_summaries(tmp_path),
        client_id=alpha.ClientId(client),
        journal=tmp_path / "mcp" / "requests.jsonl",
        session_id=S1,
    )


async def test_turn_add_takes_lease_and_writes_fallback(tmp_path: Path) -> None:
    ctx = await make_context(tmp_path)
    result = await tools.turn_add(ctx, text="вопрос")
    assert result["branch"] == 0
    assert ctx.store.lease(S1) is not None
    records = await ctx.store.read(S1)
    assert [r.kind for r in records].count(alpha.Kind.DYN) == 1


async def test_turn_add_is_idempotent_by_request_id(tmp_path: Path) -> None:
    ctx = await make_context(tmp_path)
    first = await tools.turn_add(ctx, text="вопрос", request_id="r1")
    second = await tools.turn_add(ctx, text="вопрос", request_id="r1")
    assert second.get("dup") is True
    assert second["turn_id"] == first["turn_id"]
    records = await ctx.store.read(S1)
    assert [r.kind for r in records].count(alpha.Kind.TURN_USER) == 1


async def test_note_and_context_build(tmp_path: Path) -> None:
    ctx = await make_context(tmp_path)
    user = await tools.turn_add(ctx, text="Сделай отчёт")
    answer = await tools.turn_add(
        ctx, text="Готово: artifacts/report.md", author="agent", frame_id="ctx-1@a"
    )
    noted = await tools.note(ctx, turn_id=answer["turn_id"], text="Отчёт готов")
    assert noted["dyn_id"]

    built = await tools.context_build(ctx, task="добавь риски")
    assert "[1u] Сделай отчёт" in built["prompt"]
    assert "[2a] Отчёт готов" in built["prompt"]
    assert built["frame_id"].startswith("ctx-1@")
    assert user["turn_id"]


async def test_pin_and_attach(tmp_path: Path) -> None:
    ctx = await make_context(tmp_path)
    first = await tools.turn_add(ctx, text="вопрос")
    await tools.turn_add(ctx, text="ответ", author="agent", frame_id="ctx-1@a")
    pin = await tools.pin_add(ctx, text="без таблиц")
    assert pin["pin_id"].startswith("p_")

    made = await tools.summary_make(ctx, turns=[first["turn_id"]], ratio=0.3)
    assert made["summary_id"] is None  # без раннера — сухой прогон
    assert "Сожми выделенные сообщения" in made["prompt"]


async def test_foreign_lease_is_reported(tmp_path: Path) -> None:
    ctx = await make_context(tmp_path)
    await acquire(
        ctx.store, S1, client_id=alpha.ClientId("other"), host="h", pid=1, now=tools.now()
    )
    with pytest.raises(tools.LeaseTakenError):
        await tools.turn_add(ctx, text="вопрос")


async def test_session_must_be_known(tmp_path: Path) -> None:
    ctx = await make_context(tmp_path)
    ctx = tools.Context(
        store=ctx.store,
        summaries=ctx.summaries,
        client_id=ctx.client_id,
        journal=ctx.journal,
        session_id=None,
    )
    with pytest.raises(tools.ToolUsageError):
        await tools.turn_add(ctx, text="вопрос")
