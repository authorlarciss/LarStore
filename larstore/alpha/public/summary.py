"""Выжимка диапазона: артефакт вне сессии (ADR-0017).

Адресуется не позициями сообщений, а перечнем `turn_id` и снимком линии:
поэтому правка, регенерация или смена ветки её не инвалидируют.
"""

from __future__ import annotations

from datetime import datetime
from typing import NewType

from pydantic import BaseModel, ConfigDict, Field, model_validator

from larstore.alpha.public.session import ContextMode, SessionId
from larstore.alpha.public.turn import TurnId

SummaryId = NewType("SummaryId", str)


class Snapshot(BaseModel):
    """Зафиксированное состояние линии, по которому сделана выжимка."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tip: TurnId | None = None
    line_hash: str = Field(min_length=1)
    context_mode: ContextMode
    frame_id: str | None = None


class Summary(BaseModel):
    """Выжимка выбранных сообщений, живущая отдельно от сессий."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: SummaryId
    text: str = Field(min_length=1)
    turns: tuple[TurnId, ...] = Field(min_length=1)
    snapshot: Snapshot
    source_session: SessionId
    ratio: float | None = Field(default=None, gt=0, le=1)
    orphaned: bool = False
    created_at: datetime

    @model_validator(mode="after")
    def _check(self) -> Summary:
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        if len(set(self.turns)) != len(self.turns):
            raise ValueError("turns must be unique")
        return self
