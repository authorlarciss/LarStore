"""Преобразование DTO ↔ `payload` записи лога (имена полей — по ADR-0011).

Держать это в одном месте важно: `verify` и будущий CLI обязаны читать лог
так же, как его пишут, иначе расхождение проявится только на чужой машине.
Время записи берётся из самой записи (`at`), а не из payload: иначе появится
второй источник правды.
"""

from __future__ import annotations

from typing import Any

from larstore.psi.contracts.alpha import (
    ClientId,
    DynAuthor,
    DynTurn,
    Effect,
    EffectKind,
    LeaseEvent,
    LogRecord,
    Pin,
    PinAuthor,
    Session,
    SessionId,
    Turn,
    TurnAuthor,
)


def turn_payload(turn: Turn) -> dict[str, Any]:
    """Payload для `turn_user` / `turn_agent`."""
    return {
        "turn_id": str(turn.id),
        "author": str(turn.author),
        "text": turn.text,
        "parent_id": str(turn.parent_id) if turn.parent_id is not None else None,
        "branch": turn.branch,
        "frame_id": turn.frame_id,
    }


def turn_from(record: LogRecord, session_id: SessionId) -> Turn:
    """Турн из записи; `ValueError`/`ValidationError` на плохом payload."""
    payload = record.payload
    return Turn(
        id=payload["turn_id"],
        session_id=session_id,
        author=TurnAuthor(payload["author"]),
        text=payload["text"],
        parent_id=payload.get("parent_id"),
        branch=int(payload.get("branch", 0)),
        frame_id=payload.get("frame_id"),
        created_at=record.at,
    )


def dyn_payload(turn: DynTurn) -> dict[str, Any]:
    """Payload для `dyn`."""
    return {
        "dyn_id": str(turn.id),
        "static_turn_id": str(turn.static_turn_id),
        "covers": [turn.covers_from, turn.covers_to],
        "author": str(turn.author),
        "supersedes": str(turn.supersedes) if turn.supersedes is not None else None,
        "dyn_parent": str(turn.dyn_parent) if turn.dyn_parent is not None else None,
        "text": turn.text,
    }


def dyn_from(record: LogRecord, session_id: SessionId) -> DynTurn:
    """Выжимка из записи."""
    payload = record.payload
    covers = payload["covers"]
    return DynTurn(
        id=payload["dyn_id"],
        session_id=session_id,
        static_turn_id=payload["static_turn_id"],
        covers_from=int(covers[0]),
        covers_to=int(covers[1]),
        text=payload["text"],
        author=DynAuthor(payload["author"]),
        supersedes=payload.get("supersedes"),
        dyn_parent=payload.get("dyn_parent"),
        created_at=record.at,
    )


def pin_payload(pin: Pin) -> dict[str, Any]:
    """Payload для `pin`."""
    return {
        "pin_id": str(pin.id),
        "text": pin.text,
        "author": str(pin.author),
        "supersedes": str(pin.supersedes) if pin.supersedes is not None else None,
    }


def pin_from(record: LogRecord, session_id: SessionId) -> Pin:
    """Пин из записи."""
    payload = record.payload
    return Pin(
        id=payload["pin_id"],
        session_id=session_id,
        text=payload["text"],
        author=PinAuthor(payload.get("author", "user")),
        supersedes=payload.get("supersedes"),
        created_at=record.at,
    )


def effect_payload(effect: Effect) -> dict[str, Any]:
    """Payload для `effect`."""
    return {
        "effect_id": str(effect.id),
        "effect_kind": str(effect.kind),
        "path": effect.path,
        "hash": effect.hash,
        "undo_ref": effect.undo_ref,
        "irreversible": effect.irreversible,
    }


def effect_from(record: LogRecord, session_id: SessionId) -> Effect:
    """Эффект из записи."""
    payload = record.payload
    return Effect(
        id=payload["effect_id"],
        session_id=session_id,
        kind=EffectKind(payload["effect_kind"]),
        path=payload["path"],
        hash=payload.get("hash"),
        undo_ref=payload.get("undo_ref"),
        irreversible=bool(payload.get("irreversible", False)),
        created_at=record.at,
    )


def session_payload(session: Session) -> dict[str, Any]:
    """Payload для `session_created`."""
    return {
        "role": session.role,
        "cwd": session.cwd,
        "context_mode": str(session.context_mode),
        "project": session.project,
        "parent_session": (
            str(session.parent_session) if session.parent_session is not None else None
        ),
    }


def lease_payload(
    event: LeaseEvent, client_id: ClientId, previous: ClientId | None = None
) -> dict[str, Any]:
    """Payload для `lease`: одно место для словаря событий."""
    return {
        "lease_event": str(event),
        "client_id": str(client_id),
        "previous_client_id": str(previous) if previous is not None else None,
    }
