"""Привязка выжимки к сообщению: запись лога, а не мутация (ADR-0017).

Привязка живёт в сессии, выжимка — в своём складе. Поэтому одну и ту же
выжимку можно прикрепить к сообщениям разных сессий, а история привязок
остаётся в логе.
"""

from __future__ import annotations

from datetime import datetime

from larstore.beta.public.line import turns_from
from larstore.psi.contracts.alpha import Kind, SessionId, SummaryId, TurnId
from larstore.psi.contracts.delta import IStore, LeaseMismatchError

EVENT_ATTACHED = "attached"
EVENT_DETACHED = "detached"


async def attach_summary(
    store: IStore,
    session_id: SessionId,
    summary_id: SummaryId,
    *,
    before_turn: TurnId,
    client_id: str,
    now: datetime,
    detach: bool = False,
) -> None:
    """Прикрепить (или снять) выжимку перед указанным турном."""
    lease = store.lease(session_id)
    if lease is None or str(lease.client_id) != client_id:
        raise LeaseMismatchError("привязку меняет только держатель lease")

    records = await store.read(session_id)
    turns = turns_from(records, session_id)
    if all(turn.id != before_turn for turn in turns):
        raise KeyError(f"unknown turn: {before_turn}")

    payload = {
        "summary_id": str(summary_id),
        "before_turn": str(before_turn),
        "event": EVENT_DETACHED if detach else EVENT_ATTACHED,
    }
    await store.append(session_id, Kind.ATTACHMENT, payload, at=now)
