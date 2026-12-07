"""Запись турна: статика от клиента плюс fallback-выжимка (ADR-0016).

Клиент знает координаты (родитель, ветка, seq), поэтому именно он пишет и
турн, и парную механическую выжимку. Агент позже может её улучшить через
курсорный инструмент — но 1:1 уже обеспечено.
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from larstore.beta.public.line import mechanical_excerpt, turns_from
from larstore.psi.contracts.alpha import (
    ContextMode,
    DynAuthor,
    DynId,
    DynTurn,
    Kind,
    SessionId,
    Turn,
    TurnAuthor,
    TurnId,
)
from larstore.psi.contracts.delta import IStore, dyn_payload, turn_payload


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:10]}"


def next_branch(turns: tuple[Turn, ...], parent_id: TurnId | None) -> int:
    """Индекс нового ребёнка среди детей того же родителя."""
    siblings = [turn for turn in turns if turn.parent_id == parent_id]
    return max((turn.branch for turn in siblings), default=-1) + 1


async def add_turn(
    store: IStore,
    session_id: SessionId,
    text: str,
    *,
    author: TurnAuthor,
    now: datetime,
    parent_id: TurnId | None = None,
    frame_id: str | None = None,
) -> Turn:
    """Записать турн и (в dynamic-сессии) механическую выжимку к нему."""
    session = await store.session(session_id)
    records = await store.read(session_id)
    turns = turns_from(records, session_id)

    if parent_id is None and turns:
        parent_id = turns[-1].id
    if parent_id is not None and all(turn.id != parent_id for turn in turns):
        raise KeyError(f"unknown parent turn: {parent_id}")

    parent = next((turn for turn in turns if turn.id == parent_id), None)
    if parent is None:
        if turns:
            raise ValueError("root turn must be the first turn of the session")
        if author is not TurnAuthor.USER:
            raise ValueError("session must start with a user turn")
    elif parent.author is author:
        raise ValueError(
            f"turn alternation broken: {author} turn cannot follow {parent.author} turn"
        )

    turn = Turn(
        id=TurnId(_new_id("t")),
        session_id=session_id,
        author=author,
        text=text,
        parent_id=parent_id,
        branch=next_branch(turns, parent_id),
        frame_id=frame_id,
        created_at=now,
    )
    kind = Kind.TURN_USER if author is TurnAuthor.USER else Kind.TURN_AGENT
    record = await store.append(session_id, kind, turn_payload(turn), at=now)

    if session.context_mode is ContextMode.DYNAMIC:
        fallback = DynTurn(
            id=DynId(_new_id("d")),
            session_id=session_id,
            static_turn_id=turn.id,
            covers_from=record.seq,
            covers_to=record.seq,
            text=mechanical_excerpt(text),
            author=DynAuthor.FALLBACK,
            created_at=now,
        )
        await store.append(session_id, Kind.DYN, dyn_payload(fallback), at=now)

    return turn
