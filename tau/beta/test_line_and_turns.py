"""Линия диалога и запись турнов: ветвление, позиции, fallback-выжимки."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from larstore.alpha import public as alpha
from larstore.beta.public import add_turn, line_from, position, verify
from larstore.delta._internal.store import FileStore
from larstore.delta.public.errors import UnknownSessionError

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
S1 = alpha.SessionId("s_1")


async def make_store(tmp_path: Path, mode: str = "dynamic") -> FileStore:
    store = FileStore(tmp_path)
    await store.setup(now=NOW)
    await store.create_session(
        alpha.Session(
            id=S1,
            role="work",
            cwd="/tmp/p",
            context_mode=alpha.ContextMode(mode),
            created_at=NOW,
        )
    )
    return store


async def write_dialog(store: FileStore, count: int = 2) -> list[alpha.Turn]:
    turns: list[alpha.Turn] = []
    for index in range(count):
        moment = NOW + timedelta(minutes=index * 2)
        user = await add_turn(
            store, S1, f"вопрос {index}", author=alpha.TurnAuthor.USER, now=moment
        )
        agent = await add_turn(
            store,
            S1,
            f"ответ {index}",
            author=alpha.TurnAuthor.AGENT,
            now=moment + timedelta(minutes=1),
            parent_id=user.id,
            frame_id="ctx-1@abc",
        )
        turns.extend([user, agent])
    return turns


async def test_first_turn_is_root_and_gets_fallback(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    turn = await add_turn(store, S1, "привет", author=alpha.TurnAuthor.USER, now=NOW)
    assert turn.parent_id is None
    assert turn.branch == 0
    records = await store.read(S1)
    dyns = [r for r in records if r.kind is alpha.Kind.DYN]
    assert len(dyns) == 1
    assert dyns[0].payload["author"] == alpha.DynAuthor.FALLBACK
    assert dyns[0].payload["covers"] == [2, 2]


async def test_next_turn_attaches_to_previous(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    first = await add_turn(store, S1, "вопрос", author=alpha.TurnAuthor.USER, now=NOW)
    second = await add_turn(
        store,
        S1,
        "ответ",
        author=alpha.TurnAuthor.AGENT,
        now=NOW,
        frame_id="ctx-1@abc",
    )
    assert second.parent_id == first.id
    assert second.branch == 0


async def test_regeneration_gets_next_branch(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    turns = await write_dialog(store, count=1)
    first_answer = turns[1]
    regenerated = await add_turn(
        store,
        S1,
        "ответ заново",
        author=alpha.TurnAuthor.AGENT,
        now=NOW + timedelta(minutes=5),
        parent_id=first_answer.parent_id,
        frame_id="ctx-1@def",
    )
    assert regenerated.branch == 1


async def test_line_switches_branch_by_tip(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    turns = await write_dialog(store, count=1)
    question, first_answer = turns
    second = await add_turn(
        store,
        S1,
        "альтернатива",
        author=alpha.TurnAuthor.AGENT,
        now=NOW + timedelta(minutes=5),
        parent_id=question.id,
        frame_id="ctx-1@def",
    )
    records = await store.read(S1)

    default_line = line_from(records, S1)
    assert default_line[-1].id == second.id
    assert [position(turn, i) for i, turn in enumerate(default_line, 1)] == ["1u", "2a.1"]

    first_branch = line_from(records, S1, tip=first_answer.id)
    assert first_branch[-1].id == first_answer.id
    assert [position(turn, i) for i, turn in enumerate(first_branch, 1)] == ["1u", "2a"]


async def test_static_session_writes_no_dynamics(tmp_path: Path) -> None:
    store = await make_store(tmp_path, mode="static")
    await add_turn(store, S1, "вопрос", author=alpha.TurnAuthor.USER, now=NOW)
    records = await store.read(S1)
    assert [r for r in records if r.kind is alpha.Kind.DYN] == []


async def test_unknown_parent_is_rejected(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    with pytest.raises(KeyError):
        await add_turn(
            store,
            S1,
            "ответ",
            author=alpha.TurnAuthor.AGENT,
            now=NOW,
            parent_id=alpha.TurnId("t_404"),
            frame_id="ctx-1@abc",
        )


async def test_verify_requires_coverage_in_dynamic(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    await add_turn(store, S1, "вопрос", author=alpha.TurnAuthor.USER, now=NOW)
    # портим лог вручную: турн без выжимки
    await store.append(
        S1,
        alpha.Kind.TURN_USER,
        {
            "turn_id": "t_manual",
            "author": "user",
            "text": "сирота",
            "parent_id": None,
            "branch": 1,
            "frame_id": None,
        },
        at=NOW,
    )
    records = await store.read(S1)
    problems = verify(await store.session(S1), records)
    assert alpha.ProblemKind.DYN_MISSING in {problem.kind for problem in problems}


async def test_verify_forbids_dynamics_in_static(tmp_path: Path) -> None:
    store = await make_store(tmp_path, mode="static")
    await add_turn(store, S1, "вопрос", author=alpha.TurnAuthor.USER, now=NOW)
    await store.append(
        S1,
        alpha.Kind.DYN,
        {
            "dyn_id": "d_x",
            "static_turn_id": "t_1",
            "covers": [1, 1],
            "text": "лишняя",
            "author": "agent",
            "supersedes": None,
            "dyn_parent": None,
        },
        at=NOW,
    )
    problems = verify(await store.session(S1), await store.read(S1))
    assert alpha.ProblemKind.DYN_IN_STATIC in {problem.kind for problem in problems}


async def test_unknown_session_is_an_error(tmp_path: Path) -> None:
    store = FileStore(tmp_path)
    await store.setup(now=NOW)
    with pytest.raises(UnknownSessionError):
        await add_turn(store, alpha.SessionId("s_none"), "x", author=alpha.TurnAuthor.USER, now=NOW)


async def test_alternation_is_enforced(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    user = await add_turn(store, S1, "вопрос", author=alpha.TurnAuthor.USER, now=NOW)
    answer = await add_turn(
        store,
        S1,
        "ответ",
        author=alpha.TurnAuthor.AGENT,
        now=NOW,
        parent_id=user.id,
        frame_id="ctx-1@abc",
    )
    with pytest.raises(ValueError):
        await add_turn(
            store,
            S1,
            "ответ на ответ",
            author=alpha.TurnAuthor.AGENT,
            now=NOW,
            parent_id=answer.id,
            frame_id="ctx-1@def",
        )
    with pytest.raises(ValueError):
        await add_turn(
            store,
            S1,
            "вопрос на вопрос",
            author=alpha.TurnAuthor.USER,
            now=NOW,
            parent_id=user.id,
        )


async def test_session_must_start_with_user_turn(tmp_path: Path) -> None:
    store = await make_store(tmp_path)
    with pytest.raises(ValueError):
        await add_turn(
            store,
            S1,
            "ответ без вопроса",
            author=alpha.TurnAuthor.AGENT,
            now=NOW,
            frame_id="ctx-1@abc",
        )
