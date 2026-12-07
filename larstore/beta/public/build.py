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
    SummaryId,
    Turn,
    TurnAuthor,
    TurnId,
)
from larstore.psi.contracts.delta import (
    IStore,
    ISummaries,
    UnknownSummaryError,
    dyn_from,
    effect_from,
    pin_from,
)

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


def _attached_blocks(
    records: tuple[LogRecord, ...],
    summaries: ISummaries,
) -> dict[tuple[str, str], str]:
    """Состояние привязок: (summary_id, before_turn) → attached|detached."""
    state: dict[tuple[str, str], str] = {}
    for record in records:
        if record.kind is not Kind.ATTACHMENT:
            continue
        summary_id = str(record.payload.get("summary_id") or "")
        before = str(record.payload.get("before_turn") or "")
        event = str(record.payload.get("event") or "attached")
        if summary_id and before:
            state[(summary_id, before)] = event
    return state


async def _resolve_blocks(
    state: dict[tuple[str, str], str],
    summaries: ISummaries,
) -> dict[str, list[str]]:
    blocks: dict[str, list[str]] = {}
    for (summary_id, before), event in state.items():
        if event != "attached":
            continue
        try:
            summary = await summaries.get(SummaryId(summary_id))
        except UnknownSummaryError:
            continue
        share = f", сжатие {int(summary.ratio * 100)}%" if summary.ratio else ""
        header = f"--- выжимка {summary.id} (из {summary.source_session}{share}) ---"
        blocks.setdefault(before, []).append(f"{header}\n{summary.text}")
    return blocks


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
    summaries: ISummaries | None = None,
) -> Assembled:
    """Собрать контекст сессии: окно линии + эффекты + пины + задача."""
    session = await store.session(session_id)
    records = await store.read(session_id)
    turns = line_from(records, session_id, tip=tip)

    start = max(0, len(turns) - window) if window > 0 else 0
    active = _active_dyn(records, session_id)
    blocks = (
        await _resolve_blocks(_attached_blocks(records, summaries), summaries) if summaries else {}
    )
    history: list[str] = []
    for index, turn in enumerate(turns, 1):
        if index <= start:
            continue
        history.extend(blocks.get(str(turn.id), []))
        history.append(_render_turn(turn, index, active, session.context_mode))
    return assemble(
        tools=tools,
        identity=identity,
        history=history,
        effects=_effect_lines(records, session_id),
        pins=[pin.text for pin in _active_pins(records, session_id)],
        task=task,
    )
