"""Lease: явный захват, чужой не продлить, протухание и перехват.

Правила живут в `beta`, адаптер даёт только примитивы — поэтому тест ходит
через use case, как это делает клиент.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from larstore.alpha import public as alpha
from larstore.beta.public import acquire, heartbeat, release, verify_session
from larstore.delta._internal.store import FileStore
from larstore.delta.public.errors import LeaseMismatchError, SessionBusyError

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(minutes=10)
S1 = alpha.SessionId("s_1")
CLIENT_A = alpha.ClientId("c_a")
CLIENT_B = alpha.ClientId("c_b")


async def make_store(tmp_path: Path) -> FileStore:
    store = FileStore(tmp_path)
    await store.setup(now=NOW)
    await store.create_session(alpha.Session(id=S1, role="work", cwd="/tmp/p", created_at=NOW))
    return store


async def take(store: FileStore, client: alpha.ClientId, at: datetime, **extra: Any) -> alpha.Lease:
    return await acquire(
        store,
        S1,
        client_id=client,
        host="laptop",
        pid=10,
        now=at,
        ttl_seconds=60,
        **extra,
    )


async def test_acquire_writes_lease_and_log(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    lease = await take(store, CLIENT_A, NOW)
    assert store.lease(S1) == lease
    records = await store.read(S1)
    assert records[-1].kind is alpha.Kind.LEASE
    assert records[-1].payload["lease_event"] == alpha.LeaseEvent.ACQUIRED


async def test_second_client_is_rejected_with_holder(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    await take(store, CLIENT_A, NOW)
    with pytest.raises(SessionBusyError) as error:
        await take(store, CLIENT_B, NOW + timedelta(seconds=10))
    assert error.value.holder_id == CLIENT_A
    assert error.value.since == NOW


async def test_expired_lease_is_taken_over(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    await take(store, CLIENT_A, NOW)
    taken = await take(store, CLIENT_B, NOW + timedelta(seconds=61))
    assert taken.client_id == CLIENT_B
    records = await store.read(S1)
    assert records[-1].payload["lease_event"] == alpha.LeaseEvent.TAKEN_OVER
    assert records[-1].payload["previous_client_id"] == str(CLIENT_A)


async def test_force_takes_over_live_lease(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    await take(store, CLIENT_A, NOW)
    forced = await take(store, CLIENT_B, NOW + timedelta(seconds=5), force=True)
    assert forced.client_id == CLIENT_B


async def test_heartbeat_extends_and_logs(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    await take(store, CLIENT_A, NOW)
    renewed = await heartbeat(store, S1, client_id=CLIENT_A, now=LATER)
    assert renewed.heartbeat_at == LATER
    assert (await store.read(S1))[-1].payload["lease_event"] == alpha.LeaseEvent.HEARTBEAT


async def test_foreign_client_cannot_heartbeat_or_release(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    await take(store, CLIENT_A, NOW)
    with pytest.raises(LeaseMismatchError):
        await heartbeat(store, S1, client_id=CLIENT_B, now=LATER)
    with pytest.raises(LeaseMismatchError):
        await release(store, S1, client_id=CLIENT_B, now=LATER)


async def test_release_removes_lease_and_is_idempotent(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    await take(store, CLIENT_A, NOW)
    await release(store, S1, client_id=CLIENT_A, now=NOW)
    assert store.lease(S1) is None
    await release(store, S1, client_id=CLIENT_A, now=NOW)


async def test_verify_reports_stale_lease(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    await take(store, CLIENT_A, NOW)
    problems = await verify_session(store, S1, now=NOW + timedelta(seconds=120))
    assert alpha.ProblemKind.STALE_LEASE in {problem.kind for problem in problems}


async def test_verify_reports_index_mismatch(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    store.rebuild()
    await store.append(S1, alpha.Kind.PIN, {"pin_id": "p_1", "text": "x"}, at=NOW)
    problems = await verify_session(store, S1, index=store, now=NOW)
    assert alpha.ProblemKind.INDEX_MISMATCH in {problem.kind for problem in problems}


async def test_verify_clean_session_has_no_problems(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    store.rebuild()
    assert await verify_session(store, S1, index=store, now=NOW) == ()
