"""Улучшение выжимки агентом: курсорный порт без идентификаторов (ADR-0016).

Агент передаёт только текст. `turn_id`, диапазон и `supersedes` назначает
сервер: он один знает, какой турн сейчас «в работе» и какую запись перекрыть.
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from larstore.beta.public.line import turns_from
from larstore.psi.contracts.alpha import (
    ContextMode,
    DynAuthor,
    DynId,
    DynTurn,
    Kind,
    LogRecord,
    SessionId,
    TurnId,
)
from larstore.psi.contracts.delta import IStore, LeaseMismatchError, dyn_from, dyn_payload

#: Предел агентской выжимки (ADR-0016 п.6).
MAX_AGENT_SUMMARY = 800


def _seq_of(records: tuple[LogRecord, ...], turn_id: TurnId) -> int | None:
    for record in records:
        if record.payload.get("turn_id") == turn_id:
            return record.seq
    return None


def _active_dyn(records: tuple[LogRecord, ...], session_id: SessionId) -> list[DynTurn]:
    dyns = [dyn_from(record, session_id) for record in records if record.kind is Kind.DYN]
    superseded = {str(dyn.supersedes) for dyn in dyns if dyn.supersedes is not None}
    return [dyn for dyn in dyns if str(dyn.id) not in superseded]


async def write_summary(
    store: IStore,
    session_id: SessionId,
    *,
    at_turn: TurnId,
    text: str,
    client_id: str,
    now: datetime,
) -> DynTurn:
    """Перекрыть активную выжимку турна агентской версией."""
    session = await store.session(session_id)
    if session.context_mode is ContextMode.STATIC:
        raise ValueError("в static-сессии динамического слоя нет")
    lease = store.lease(session_id)
    if lease is None or str(lease.client_id) != client_id:
        raise LeaseMismatchError("выжимку пишет только держатель lease")

    cleaned = " ".join(text.split())
    if not cleaned:
        raise ValueError("выжимка не может быть пустой")
    if len(cleaned) > MAX_AGENT_SUMMARY:
        raise ValueError(f"выжимка длиннее {MAX_AGENT_SUMMARY} символов")

    records = await store.read(session_id)
    turns = turns_from(records, session_id)
    if all(turn.id != at_turn for turn in turns):
        raise KeyError(f"unknown turn: {at_turn}")

    seq = _seq_of(records, at_turn)
    previous = next(
        (dyn for dyn in _active_dyn(records, session_id) if dyn.static_turn_id == at_turn),
        None,
    )
    dyn = DynTurn(
        id=DynId(f"d_{uuid4().hex[:10]}"),
        session_id=session_id,
        static_turn_id=at_turn,
        covers_from=previous.covers_from if previous is not None else (seq or 0),
        covers_to=previous.covers_to if previous is not None else (seq or 0),
        text=cleaned,
        author=DynAuthor.AGENT,
        supersedes=previous.id if previous is not None else None,
        dyn_parent=previous.id if previous is not None else None,
        created_at=now,
    )
    await store.append(session_id, Kind.DYN, dyn_payload(dyn), at=now)
    return dyn
