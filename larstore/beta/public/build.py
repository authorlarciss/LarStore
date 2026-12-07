"""Сборка контекста из хранилища: линия, окно, привязки, пины (ADR-0013/0017).

`assemble` остаётся чистой функцией; здесь — единственное место, где чтение
хранилища превращается в её аргументы. Поэтому байт-стабильность проверяется
на `assemble`, а удобство — здесь.
"""

from __future__ import annotations

from datetime import datetime

from larstore.beta.public.context import assemble
from larstore.beta.public.line import line_from, position
from larstore.psi.contracts.alpha import (
    Assembled,
    ContextMode,
    DynTurn,
    Kind,
    LogRecord,
    Pin,
    SessionId,
    Turn,
    TurnAuthor,
    TurnId,
)
from larstore.psi.contracts.delta import IStore, dyn_from, effect_from, pin_from

#: Размер окна по умолчанию: сколько последних турнов линии подавать.
DEFAULT_WINDOW = 20


def _active_dyn(records: tuple[LogRecord, ...], session_id: SessionId) -> dict[str, DynTurn]:
    dyns = [dyn_from(record, session_id) for record in records if record.kind is Kind.DYN]
    superseded = {str(dyn.supersedes) for dyn in dyns if dyn.supersedes is not None}
    result: dict[str, DynTurn] = {}
    for dyn in dyns:
        if str(dyn.id) not in superseded:
            result[str(dyn.static_turn_id)] = dyn
    return result


def _active_pins(records: tuple[LogRecord, ...], session_id: SessionId) -> list[Pin]:
    pins = [pin_from(record, session_id) for record in records if record.kind is Kind.PIN]
    superseded = {str(pin.supersedes) for pin in pins if pin.supersedes is not None}
    return [pin for pin in pins if str(pin.id) not in superseded]


def _effect_lines(records: tuple[LogRecord, ...], session_id: SessionId) -> list[str]:
    return [
        f"{effect.kind} {effect.path}"
        for effect in (
            effect_from(record, session_id) for record in records if record.kind is Kind.EFFECT
        )
    ]


def _render_turn(
    turn: Turn,
    index: int,
    active: dict[str, DynTurn],
    mode: ContextMode,
) -> str:
    """Пользовательские турны — дословно, ответы агента — активной выжимкой."""
    text = turn.text
    if mode is ContextMode.DYNAMIC and turn.author is TurnAuthor.AGENT:
        dyn = active.get(str(turn.id))
        if dyn is not None:
            text = dyn.text
    return f"[{position(turn, index)}] {' '.join(text.split())}"


async def build_context(
    store: IStore,
    session_id: SessionId,
    *,
    task: str,
    tools: str = "",
    identity: str = "",
    window: int = DEFAULT_WINDOW,
    tip: TurnId | None = None,
    now: datetime | None = None,
) -> Assembled:
    """Собрать контекст сессии: окно линии + эффекты + пины + задача."""
    session = await store.session(session_id)
    records = await store.read(session_id)
    turns = line_from(records, session_id, tip=tip)

    start = max(0, len(turns) - window) if window > 0 else 0
    active = _active_dyn(records, session_id)
    history = [
        _render_turn(turn, index, active, session.context_mode)
        for index, turn in enumerate(turns, 1)
        if index > start
    ]
    return assemble(
        tools=tools,
        identity=identity,
        history=history,
        effects=_effect_lines(records, session_id),
        pins=[pin.text for pin in _active_pins(records, session_id)],
        task=task,
    )
