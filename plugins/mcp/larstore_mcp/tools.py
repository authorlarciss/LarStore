"""Инструменты MCP: содержание от агента, координаты от хранилища.

Здесь живёт вся логика инструментов, без зависимости от MCP-протокола:
поэтому она тестируется обычными тестами. `server.py` только описывает схемы
и раскладывает вызовы.

Инварианты (ADR-0016/0017):
- агент не передаёт `turn_id`/`covers`/`seq` — их назначает хранилище;
- `client_id` тоже не в схеме инструмента: lease берёт сам сервер;
- запись идемпотентна по `request_id` — агент может повторить вызов.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from larstore.psi.contracts.alpha import (
    Assembled,
    ClientId,
    PinId,
    SessionId,
    SummaryId,
    TurnAuthor,
    TurnId,
)
from larstore.psi.contracts.beta import (
    acquire,
    add_pin,
    add_turn,
    attach_summary,
    build_context,
    heartbeat,
    is_expired,
    make_range_summary,
    write_summary,
)
from larstore.psi.contracts.delta import IStore, ISummaries, SessionBusyError


class LeaseTakenError(RuntimeError):
    """Сессию ведёт другой клиент."""


class ToolUsageError(ValueError):
    """Неверные аргументы инструмента."""


@dataclass(frozen=True, slots=True)
class Context:
    """Всё, что нужно инструментам: хранилище, склад и личность клиента."""

    store: IStore
    summaries: ISummaries
    client_id: ClientId
    session_id: SessionId | None = None
    ttl_seconds: int = 600


def now() -> datetime:
    """Текущее время: одна точка, чтобы тесты могли подменить."""
    return datetime.now(UTC)


async def ensure_lease(ctx: Context, session_id: SessionId) -> None:
    """Взять lease или продлить свой; чужой живой — отказ."""
    current = ctx.store.lease(session_id)
    moment = now()
    if (
        current is not None
        and current.client_id == ctx.client_id
        and not is_expired(current, moment)
    ):
        await heartbeat(ctx.store, session_id, client_id=ctx.client_id, now=moment)
        return
    try:
        await acquire(
            ctx.store,
            session_id,
            client_id=ctx.client_id,
            host="mcp",
            pid=os.getpid(),
            now=moment,
            ttl_seconds=ctx.ttl_seconds,
        )
    except SessionBusyError as error:
        raise LeaseTakenError(f"session {session_id} is held by {error.holder_id}") from error


def _session(ctx: Context, session: str | None) -> SessionId:
    if session:
        return SessionId(session)
    if ctx.session_id is None:
        raise ToolUsageError("session не задан ни в инструменте, ни в конфигурации")
    return ctx.session_id


def _request(records: Sequence[Any], request_id: str | None) -> dict[str, Any] | None:
    """Результат уже выполненного запроса (идемпотентность по request_id)."""
    if not request_id:
        return None
    for record in records:
        payload = record.payload
        if payload.get("kind") == "request" and payload.get("request_id") == request_id:
            result = payload.get("result")
            return result if isinstance(result, dict) else None
    return None


async def _remember(
    ctx: Context,
    session_id: SessionId,
    request_id: str | None,
    tool: str,
    result: dict[str, Any],
) -> None:
    """Записать результат вызова, чтобы повтор не создал дубль."""
    if not request_id:
        return
    from larstore.psi.contracts.alpha import Kind

    await ctx.store.append(
        session_id,
        Kind.REQUEST,
        {"kind": "request", "request_id": request_id, "tool": tool, "result": result},
        at=now(),
    )


async def context_build(
    ctx: Context,
    *,
    session: str | None = None,
    task: str,
    tools: str = "",
    identity: str = "",
    window: int = 20,
    tip: str | None = None,
) -> dict[str, Any]:
    """Собрать контекст сессии: промпт и отпечаток."""
    session_id = _session(ctx, session)
    assembled: Assembled = await build_context(
        ctx.store,
        session_id,
        task=task,
        tools=tools,
        identity=identity,
        window=window,
        tip=TurnId(tip) if tip else None,
        summaries=ctx.summaries,
    )
    return {"frame_id": assembled.frame_id, "prompt": assembled.prompt}


async def turn_add(
    ctx: Context,
    *,
    text: str,
    author: str = "user",
    parent_id: str | None = None,
    frame_id: str | None = None,
    request_id: str | None = None,
    session: str | None = None,
) -> dict[str, Any]:
    """Добавить турн; повтор по `request_id` возвращает тот же результат."""
    session_id = _session(ctx, session)
    records = await ctx.store.read(session_id)
    duplicate = _request(records, request_id)
    if duplicate is not None:
        return {"turn_id": duplicate.get("turn_id"), "branch": duplicate.get("branch"), "dup": True}

    await ensure_lease(ctx, session_id)
    turn = await add_turn(
        ctx.store,
        session_id,
        text,
        author=TurnAuthor(author),
        now=now(),
        parent_id=TurnId(parent_id) if parent_id else None,
        frame_id=frame_id,
    )
    result = {"turn_id": str(turn.id), "branch": turn.branch}
    await _remember(ctx, session_id, request_id, "turn_add", result)
    return result


async def note(
    ctx: Context,
    *,
    turn_id: str,
    text: str,
    request_id: str | None = None,
    session: str | None = None,
) -> dict[str, Any]:
    """Заменить выжимку турна агентской версией."""
    session_id = _session(ctx, session)
    records = await ctx.store.read(session_id)
    duplicate = _request(records, request_id)
    if duplicate is not None:
        return {"dyn_id": duplicate.get("dyn_id"), "dup": True}
    await ensure_lease(ctx, session_id)
    dyn = await write_summary(
        ctx.store,
        session_id,
        at_turn=TurnId(turn_id),
        text=text,
        client_id=str(ctx.client_id),
        now=now(),
    )
    result = {"dyn_id": str(dyn.id)}
    await _remember(ctx, session_id, request_id, "note", result)
    return result


async def pin_add(
    ctx: Context,
    *,
    text: str,
    supersedes: str | None = None,
    request_id: str | None = None,
    session: str | None = None,
) -> dict[str, Any]:
    """Добавить пин (правило, которое обязано пережить сжатие)."""
    session_id = _session(ctx, session)
    records = await ctx.store.read(session_id)
    duplicate = _request(records, request_id)
    if duplicate is not None:
        return {"pin_id": duplicate.get("pin_id"), "dup": True}
    await ensure_lease(ctx, session_id)
    pin = await add_pin(
        ctx.store,
        session_id,
        text,
        client_id=ctx.client_id,
        now=now(),
        supersedes=PinId(supersedes) if supersedes else None,
    )
    result = {"pin_id": str(pin.id)}
    await _remember(ctx, session_id, request_id, "pin_add", result)
    return result


async def attach(
    ctx: Context,
    *,
    summary_id: str,
    before_turn: str,
    detach: bool = False,
    request_id: str | None = None,
    session: str | None = None,
) -> dict[str, Any]:
    """Привязать (или отвязать) выжимку перед сообщением."""
    session_id = _session(ctx, session)
    await ensure_lease(ctx, session_id)
    await attach_summary(
        ctx.store,
        session_id,
        SummaryId(summary_id),
        before_turn=TurnId(before_turn),
        client_id=str(ctx.client_id),
        now=now(),
        detach=detach,
    )
    return {"attached": not detach, "summary_id": summary_id}


async def summary_make(
    ctx: Context,
    *,
    turns: Sequence[str],
    ratio: float | None = None,
    request_id: str | None = None,
    session: str | None = None,
) -> dict[str, Any]:
    """Собрать промпт для выжимки диапазона (без раннера — сухой прогон)."""
    session_id = _session(ctx, session)
    await ensure_lease(ctx, session_id)
    summary, prompt = await make_range_summary(
        ctx.store,
        ctx.summaries,
        session_id,
        turns=[TurnId(turn) for turn in turns],
        runner=None,
        client_id=str(ctx.client_id),
        now=now(),
        ratio=ratio,
    )
    return {"summary_id": str(summary.id) if summary else None, "prompt": prompt}


TOOLS: dict[str, Any] = {
    "context_build": context_build,
    "turn_add": turn_add,
    "note": note,
    "pin_add": pin_add,
    "attach": attach,
    "summary_make": summary_make,
}
