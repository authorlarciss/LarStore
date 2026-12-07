"""Склад выжимок диапазона и привязки к сообщениям."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from larstore.alpha import public as alpha
from larstore.beta.public import acquire, add_turn, attach_summary, verify
from larstore.delta._internal.store import FileStore
from larstore.delta._internal.summaries import FileSummaries, UnknownSummaryError
from larstore.delta.public.errors import LeaseMismatchError

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
S1 = alpha.SessionId("s_1")
S2 = alpha.SessionId("s_2")
CLIENT = alpha.ClientId("c_1")


def make_summary(**overrides: Any) -> alpha.Summary:
    data: dict[str, Any] = {
        "id": alpha.SummaryId("sm_1"),
        "text": "решили: без таблиц",
        "turns": (alpha.TurnId("t_1"),),
        "snapshot": alpha.Snapshot(
            tip=alpha.TurnId("t_1"),
            line_hash="abc123",
            context_mode=alpha.ContextMode.DYNAMIC,
            frame_id="ctx-1@aaa",
        ),
        "source_session": S1,
        "ratio": 0.3,
        "created_at": NOW,
    }
    data.update(overrides)
    return alpha.Summary(**data)


async def test_summary_store_roundtrip(tmp_path: Path) -> None:
    store = FileSummaries(tmp_path)
    summary = make_summary()
    await store.save(summary)
    restored = await store.get(summary.id)
    assert restored == summary
    assert [item.id for item in await store.list()] == [summary.id]
    assert (tmp_path / "summaries" / "sm_1.toml").exists()


async def test_summary_store_rejects_unknown(tmp_path: Path) -> None:
    store = FileSummaries(tmp_path)
    with pytest.raises(UnknownSummaryError):
        await store.get(alpha.SummaryId("sm_none"))
    assert await store.list() == ()


async def test_summary_requires_unique_turns() -> None:
    with pytest.raises(ValueError):
        make_summary(turns=(alpha.TurnId("t_1"), alpha.TurnId("t_1")))
    with pytest.raises(ValueError):
        make_summary(created_at=datetime(2026, 12, 7))


async def make_session(store: FileStore, session_id: alpha.SessionId) -> None:
    await store.setup(now=NOW)
    await store.create_session(
        alpha.Session(id=session_id, role="work", cwd="/tmp/p", created_at=NOW)
    )
    await acquire(store, session_id, client_id=CLIENT, host="h", pid=1, now=NOW)


async def test_attach_summary_records_event(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    await make_session(store, S1)
    user = await add_turn(store, S1, "вопрос", author=alpha.TurnAuthor.USER, now=NOW)
    await attach_summary(
        store,
        S1,
        alpha.SummaryId("sm_1"),
        before_turn=user.id,
        client_id="c_1",
        now=NOW + timedelta(seconds=1),
    )
    records = await store.read(S1)
    attachments = [r for r in records if r.kind is alpha.Kind.ATTACHMENT]
    assert len(attachments) == 1
    assert attachments[0].payload["event"] == "attached"
    assert verify(await store.session(S1), records) == ()


async def test_attach_requires_lease_and_known_turn(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    await make_session(store, S1)
    user = await add_turn(store, S1, "вопрос", author=alpha.TurnAuthor.USER, now=NOW)
    with pytest.raises(LeaseMismatchError):
        await attach_summary(
            store, S1, alpha.SummaryId("sm_1"), before_turn=user.id, client_id="c_x", now=NOW
        )
    with pytest.raises(KeyError):
        await attach_summary(
            store,
            S1,
            alpha.SummaryId("sm_1"),
            before_turn=alpha.TurnId("t_404"),
            client_id="c_1",
            now=NOW,
        )


async def test_verify_flags_attachment_to_missing_turn(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    await make_session(store, S1)
    await store.append(
        S1,
        alpha.Kind.ATTACHMENT,
        {"summary_id": "sm_1", "before_turn": "t_nope", "event": "attached"},
        at=NOW,
    )
    problems = verify(await store.session(S1), await store.read(S1))
    assert alpha.ProblemKind.BAD_PAYLOAD in {problem.kind for problem in problems}
