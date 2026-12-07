"""Use case «добавить пин»: правило, а не аргументы командной строки.

Живёт в `beta`, потому что это бизнес-правило: писать пин может только
держатель lease (ADR-0012), id и payload — забота хранилища, а не клиента.
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from larstore.psi.contracts.alpha import ClientId, Kind, Pin, PinAuthor, PinId, SessionId
from larstore.psi.contracts.delta import IStore, LeaseMismatchError, pin_payload


async def add_pin(
    store: IStore,
    session_id: SessionId,
    text: str,
    *,
    client_id: ClientId,
    now: datetime,
    supersedes: PinId | None = None,
) -> Pin:
    """Добавить пин от держателя lease и вернуть записанное."""
    lease = store.lease(session_id)
    if lease is None or lease.client_id != client_id:
        raise LeaseMismatchError("пин добавляет только держатель lease")
    pin = Pin(
        id=PinId(f"p_{uuid4().hex[:10]}"),
        session_id=session_id,
        text=text,
        author=PinAuthor.USER,
        supersedes=supersedes,
        created_at=now,
    )
    await store.append(session_id, Kind.PIN, pin_payload(pin), at=now)
    return pin
