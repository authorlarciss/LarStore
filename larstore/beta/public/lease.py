"""Политика lease и проверки сессии: правила, а не файлы.

Адаптер хранилища даёт примитивы (`lease`, `put_lease`, `drop_lease`,
`append`), а правила живут здесь: кто может захватить, когда захват считается
протухшим, что писать в лог при перехвате. Поэтому второй бэкенд не
переписывает политику — он реализует порт.
"""

from __future__ import annotations

from datetime import UTC, datetime

from larstore.beta.public.verify import verify
from larstore.psi.contracts.alpha import (
    ClientId,
    Kind,
    Lease,
    LeaseEvent,
    Problem,
    ProblemKind,
    SessionId,
)
from larstore.psi.contracts.delta import (
    IIndex,
    IStore,
    LeaseMismatchError,
    SessionBusyError,
    lease_payload,
)


def is_expired(lease: Lease, now: datetime) -> bool:
    """Протух ли захват: heartbeat + ttl < now."""
    return (now - lease.heartbeat_at).total_seconds() > lease.ttl_seconds


async def acquire(
    store: IStore,
    session_id: SessionId,
    *,
    client_id: ClientId,
    host: str,
    pid: int,
    now: datetime,
    ttl_seconds: int = 300,
    force: bool = False,
) -> Lease:
    """Явный захват права записи (ADR-0012)."""
    await store.session(session_id)
    current = store.lease(session_id)
    previous: ClientId | None = None
    if current is not None:
        if not (force or is_expired(current, now)):
            raise SessionBusyError(current)
        previous = current.client_id

    lease = Lease(
        client_id=client_id,
        host=host,
        pid=pid,
        acquired_at=now,
        heartbeat_at=now,
        ttl_seconds=ttl_seconds,
    )
    if not store.put_lease(session_id, lease, exclusive=current is None):
        holder = store.lease(session_id)
        raise SessionBusyError(holder if holder is not None else lease)

    event = LeaseEvent.ACQUIRED if current is None else LeaseEvent.TAKEN_OVER
    await store.append(session_id, Kind.LEASE, lease_payload(event, client_id, previous), at=now)
    return lease


async def heartbeat(
    store: IStore, session_id: SessionId, *, client_id: ClientId, now: datetime
) -> Lease:
    """Продлить захват; чужой не продлеваем."""
    lease = store.lease(session_id)
    if lease is None:
        raise LeaseMismatchError("no active lease")
    if lease.client_id != client_id:
        raise LeaseMismatchError(f"lease belongs to {lease.client_id}")
    renewed = lease.model_copy(update={"heartbeat_at": now})
    store.put_lease(session_id, renewed, exclusive=False)
    await store.append(
        session_id, Kind.LEASE, lease_payload(LeaseEvent.HEARTBEAT, client_id), at=now
    )
    return renewed


async def release(
    store: IStore, session_id: SessionId, *, client_id: ClientId, now: datetime
) -> None:
    """Снять захват; чужой не снимаем, отсутствующий — не ошибка."""
    lease = store.lease(session_id)
    if lease is None:
        return
    if lease.client_id != client_id:
        raise LeaseMismatchError(f"lease belongs to {lease.client_id}")
    store.drop_lease(session_id)
    await store.append(
        session_id, Kind.LEASE, lease_payload(LeaseEvent.RELEASED, client_id), at=now
    )


async def verify_session(
    store: IStore,
    session_id: SessionId,
    *,
    context: str | None = None,
    index: IIndex | None = None,
    now: datetime | None = None,
) -> tuple[Problem, ...]:
    """Содержимое лога + сверка индекса + состояние lease (ADR-0013)."""
    session = await store.session(session_id)
    records = await store.read(session_id)
    problems = list(verify(session, records, context=context))

    if index is not None:
        actual = index.records(session_id)
        if actual is not None and actual != len(records):
            problems.append(
                Problem(
                    kind=ProblemKind.INDEX_MISMATCH,
                    detail=f"{session_id}: в логе {len(records)}, в индексе {actual}",
                )
            )

    lease = store.lease(session_id)
    moment = now or datetime.now(UTC)
    if lease is not None and is_expired(lease, moment):
        problems.append(
            Problem(
                kind=ProblemKind.STALE_LEASE,
                detail=f"{lease.client_id} since {lease.acquired_at.isoformat()}",
            )
        )
    return tuple(problems)
