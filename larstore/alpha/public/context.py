"""Формат контекста и его версия.

Версия формата — отдельная сущность, а не деталь реализации: она входит в
`frame_id`, поэтому по любому ответу агента видно, **в каком формате** ему
подали контекст. Изменение формата — новая версия, а не тихая правка.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ProblemKind(StrEnum):
    """Вид нарушения инварианта (ADR-0013)."""

    SCHEMA_FUTURE = "schema_future"
    SEQ_GAP = "seq_gap"
    DANGLING_SUPERSEDE = "dangling_supersede"
    COVERS_OVERLAP = "covers_overlap"
    DYN_WITHOUT_TURN = "dyn_without_turn"
    DYN_MISSING = "dyn_missing"
    DYN_DUPLICATE = "dyn_duplicate"
    DYN_IN_STATIC = "dyn_in_static"
    TURN_ALTERNATION = "turn_alternation"
    PIN_NOT_IN_CONTEXT = "pin_not_in_context"
    EFFECT_WITHOUT_UNDO = "effect_without_undo"
    BAD_PAYLOAD = "bad_payload"
    INDEX_MISMATCH = "index_mismatch"
    STALE_LEASE = "stale_lease"


class Problem(BaseModel):
    """Одно найденное нарушение."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: ProblemKind
    detail: str = Field(min_length=1)


class Assembled(BaseModel):
    """Результат сборки: готовый промпт и его отпечаток."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    prompt: str
    frame_id: str
