"""Проверка инвариантов лога: каждая строка таблицы ADR-0013 ловит свой дефект."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from larstore.alpha import public as alpha
from larstore.beta.public import assemble, verify
from larstore.psi.contracts.delta import dyn_payload, pin_payload, turn_payload

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
S1 = alpha.SessionId("s_1")
SESSION = alpha.Session(id=S1, role="work", cwd="/tmp/p", created_at=NOW)


def record(seq: int, kind: alpha.Kind, payload: dict[str, Any]) -> alpha.LogRecord:
    return alpha.LogRecord(seq=seq, at=NOW, kind=kind, payload=payload)


def user_turn(turn_id: str = "t_1", **overrides: Any) -> alpha.Turn:
    data: dict[str, Any] = {
        "id": alpha.TurnId(turn_id),
        "session_id": S1,
        "author": alpha.TurnAuthor.USER,
        "text": "промпт",
        "created_at": NOW,
    }
    data.update(overrides)
    return alpha.Turn(**data)


def test_clean_log_has_no_problems() -> None:
    turn = user_turn()
    covered = alpha.DynTurn(
        id=alpha.DynId("d_1"),
        session_id=S1,
        static_turn_id=turn.id,
        covers_from=1,
        covers_to=1,
        text="кратко",
        author=alpha.DynAuthor.AGENT,
        created_at=NOW,
    )
    records = [
        record(1, alpha.Kind.TURN_USER, turn_payload(turn)),
        record(2, alpha.Kind.DYN, dyn_payload(covered)),
        record(
            3,
            alpha.Kind.PIN,
            pin_payload(
                alpha.Pin(id=alpha.PinId("p_1"), session_id=S1, text="без таблиц", created_at=NOW)
            ),
        ),
    ]
    context = assemble(tools="t", identity="i", pins=["без таблиц"], task="x").prompt
    assert verify(SESSION, records, context=context) == ()


def test_sequence_gap_is_detected() -> None:
    records = [
        record(1, alpha.Kind.ERROR, {"detail": "x"}),
        record(3, alpha.Kind.ERROR, {"detail": "y"}),
    ]
    problems = verify(SESSION, records)
    assert [problem.kind for problem in problems] == [alpha.ProblemKind.SEQ_GAP]


def test_dangling_supersede_is_detected() -> None:
    pin = alpha.Pin(
        id=alpha.PinId("p_2"),
        session_id=S1,
        text="правило",
        supersedes=alpha.PinId("p_404"),
        created_at=NOW,
    )
    problems = verify(SESSION, [record(1, alpha.Kind.PIN, pin_payload(pin))])
    assert alpha.ProblemKind.DANGLING_SUPERSEDE in {problem.kind for problem in problems}


def test_dyn_without_static_turn_is_detected() -> None:
    dyn = alpha.DynTurn(
        id=alpha.DynId("d_1"),
        session_id=S1,
        static_turn_id=alpha.TurnId("t_404"),
        covers_from=0,
        covers_to=1,
        text="выжимка",
        author=alpha.DynAuthor.AGENT,
        created_at=NOW,
    )
    problems = verify(SESSION, [record(1, alpha.Kind.DYN, dyn_payload(dyn))])
    assert alpha.ProblemKind.DYN_WITHOUT_TURN in {problem.kind for problem in problems}


def test_overlapping_active_dyn_is_detected() -> None:
    turn = user_turn()
    first = alpha.DynTurn(
        id=alpha.DynId("d_1"),
        session_id=S1,
        static_turn_id=turn.id,
        covers_from=0,
        covers_to=5,
        text="a",
        author=alpha.DynAuthor.AGENT,
        created_at=NOW,
    )
    second = alpha.DynTurn(
        id=alpha.DynId("d_2"),
        session_id=S1,
        static_turn_id=turn.id,
        covers_from=3,
        covers_to=9,
        text="b",
        author=alpha.DynAuthor.AGENT,
        created_at=NOW,
    )
    records = [
        record(1, alpha.Kind.TURN_USER, turn_payload(turn)),
        record(2, alpha.Kind.DYN, dyn_payload(first)),
        record(3, alpha.Kind.DYN, dyn_payload(second)),
    ]
    kinds = {problem.kind for problem in verify(SESSION, records)}
    assert alpha.ProblemKind.COVERS_OVERLAP in kinds


def test_superseded_dyn_does_not_overlap() -> None:
    turn = user_turn()
    first = alpha.DynTurn(
        id=alpha.DynId("d_1"),
        session_id=S1,
        static_turn_id=turn.id,
        covers_from=0,
        covers_to=5,
        text="a",
        author=alpha.DynAuthor.AGENT,
        created_at=NOW,
    )
    second = alpha.DynTurn(
        id=alpha.DynId("d_2"),
        session_id=S1,
        static_turn_id=turn.id,
        covers_from=0,
        covers_to=5,
        text="b",
        author=alpha.DynAuthor.AGENT,
        supersedes=alpha.DynId("d_1"),
        created_at=NOW,
    )
    records = [
        record(1, alpha.Kind.TURN_USER, turn_payload(turn)),
        record(2, alpha.Kind.DYN, dyn_payload(first)),
        record(3, alpha.Kind.DYN, dyn_payload(second)),
    ]
    assert verify(SESSION, records) == ()


def test_pin_missing_from_context_is_detected() -> None:
    pin = alpha.Pin(id=alpha.PinId("p_1"), session_id=S1, text="без таблиц", created_at=NOW)
    context = assemble(tools="t", identity="i", pins=[], task="x").prompt
    problems = verify(SESSION, [record(1, alpha.Kind.PIN, pin_payload(pin))], context=context)
    assert [problem.kind for problem in problems] == [alpha.ProblemKind.PIN_NOT_IN_CONTEXT]


def test_bad_payload_is_reported_not_raised() -> None:
    problems = verify(SESSION, [record(1, alpha.Kind.TURN_USER, {"turn_id": "t_1"})])
    assert alpha.ProblemKind.BAD_PAYLOAD in {problem.kind for problem in problems}


def test_bad_effect_payload_is_reported() -> None:
    broken = {"effect_id": "e_1", "effect_kind": "write", "path": "a.py"}
    problems = verify(SESSION, [record(1, alpha.Kind.EFFECT, broken)])
    assert alpha.ProblemKind.BAD_PAYLOAD in {problem.kind for problem in problems}


@pytest.mark.parametrize("kind", [alpha.Kind.EVENT, alpha.Kind.LEASE])
def test_unknown_payloads_are_tolerated(kind: alpha.Kind) -> None:
    assert verify(SESSION, [record(1, kind, {"anything": 1})]) == ()
