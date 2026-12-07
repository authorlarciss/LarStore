"""Инварианты DTO: записи формата, а не поведение (ADR-0011, ADR-0014)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from larstore.alpha import public as alpha

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
S1 = alpha.SessionId("s_1")
S0 = alpha.SessionId("s_0")
T1 = alpha.TurnId("t_1")
T2 = alpha.TurnId("t_2")
D1 = alpha.DynId("d_1")
E1 = alpha.EffectId("e_1")
E2 = alpha.EffectId("e_2")
C1 = alpha.ClientId("c_1")


def session(**overrides: Any) -> alpha.Session:
    data: dict[str, Any] = {"id": S1, "role": "work", "cwd": "/tmp/project", "created_at": NOW}
    data.update(overrides)
    return alpha.Session(**data)


def test_session_is_frozen_and_timezone_aware() -> None:
    entity = session()
    with pytest.raises(ValidationError):
        entity.role = "chat"
    with pytest.raises(ValidationError):
        session(created_at=datetime(2026, 12, 7, 10, 0))


def test_static_session_cannot_inherit() -> None:
    with pytest.raises(ValidationError):
        session(context_mode=alpha.ContextMode.STATIC, parent_session=S0)


def test_agent_turn_requires_frame_id() -> None:
    base: dict[str, Any] = {"id": T1, "session_id": S1, "text": "ответ", "created_at": NOW}
    with pytest.raises(ValidationError):
        alpha.Turn(author=alpha.TurnAuthor.AGENT, **base)
    turn = alpha.Turn(author=alpha.TurnAuthor.AGENT, frame_id="work@abc", **base)
    assert turn.frame_id == "work@abc"


def test_user_turn_cannot_carry_frame_id() -> None:
    with pytest.raises(ValidationError):
        alpha.Turn(
            id=T2,
            session_id=S1,
            author=alpha.TurnAuthor.USER,
            text="промпт",
            frame_id="work@abc",
            created_at=NOW,
        )


def test_dyn_turn_rejects_inverted_range() -> None:
    with pytest.raises(ValidationError):
        alpha.DynTurn(
            id=D1,
            session_id=S1,
            static_turn_id=T1,
            covers_from=5,
            covers_to=3,
            text="выжимка",
            author=alpha.DynAuthor.AGENT,
            created_at=NOW,
        )


def test_write_effect_requires_undo_ref_or_irreversible() -> None:
    base: dict[str, Any] = {
        "id": E1,
        "session_id": S1,
        "kind": alpha.EffectKind.WRITE,
        "path": "src/a.py",
        "created_at": NOW,
    }
    with pytest.raises(ValidationError):
        alpha.Effect(**base)
    assert alpha.Effect(undo_ref="git:abc", **base).undo_ref == "git:abc"
    assert alpha.Effect(irreversible=True, **base).irreversible is True


def test_irreversible_effect_cannot_have_undo_ref() -> None:
    with pytest.raises(ValidationError):
        alpha.Effect(
            id=E2,
            session_id=S1,
            kind=alpha.EffectKind.EXEC,
            path="rm -rf build",
            undo_ref="git:abc",
            irreversible=True,
            created_at=NOW,
        )


def test_lease_heartbeat_cannot_precede_acquisition() -> None:
    with pytest.raises(ValidationError):
        alpha.Lease(
            client_id=C1,
            host="laptop",
            pid=100,
            acquired_at=NOW,
            heartbeat_at=datetime(2026, 12, 7, 9, 59, tzinfo=UTC),
            ttl_seconds=60,
        )


def test_turn_cannot_be_own_parent() -> None:
    with pytest.raises(ValidationError):
        alpha.Turn(
            id=T1,
            session_id=S1,
            author=alpha.TurnAuthor.USER,
            text="промпт",
            parent_id=T1,
            created_at=NOW,
        )


def test_dyn_turn_cannot_supersede_itself() -> None:
    with pytest.raises(ValidationError):
        alpha.DynTurn(
            id=D1,
            session_id=S1,
            static_turn_id=T1,
            covers_from=0,
            covers_to=1,
            text="выжимка",
            author=alpha.DynAuthor.AGENT,
            supersedes=D1,
            created_at=NOW,
        )


def test_pin_cannot_supersede_itself() -> None:
    pin_id = alpha.PinId("p_1")
    with pytest.raises(ValidationError):
        alpha.Pin(id=pin_id, session_id=S1, text="правило", supersedes=pin_id, created_at=NOW)


def test_pin_and_dyn_require_timezone_aware_time() -> None:
    with pytest.raises(ValidationError):
        alpha.Pin(
            id=alpha.PinId("p_2"), session_id=S1, text="правило", created_at=datetime(2026, 12, 7)
        )
    with pytest.raises(ValidationError):
        alpha.DynTurn(
            id=D1,
            session_id=S1,
            static_turn_id=T1,
            covers_from=0,
            covers_to=0,
            text="выжимка",
            author=alpha.DynAuthor.AGENT,
            created_at=datetime(2026, 12, 7),
        )


def test_lease_requires_positive_pid_and_ttl() -> None:
    with pytest.raises(ValidationError):
        alpha.Lease(
            client_id=C1,
            host="laptop",
            pid=0,
            acquired_at=NOW,
            heartbeat_at=NOW,
            ttl_seconds=0,
        )
