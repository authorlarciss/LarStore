"""Выжимка (динамический слой): то, что агент помнит о прошлом турне.

Выжимка не заменяет статику, а ссылается на неё: `static_turn_id` и `covers`
назначает хранилище (структурный провенанс). Пересборка выжимки — новая
запись с `supersedes`, старая остаётся навсегда.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import NewType

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .session import SessionId
from .turn import TurnId

DynId = NewType("DynId", str)


class DynAuthor(StrEnum):
    """Кто написал выжимку: агент или механическое заполнение (ADR-0016)."""

    AGENT = "agent"
    FALLBACK = "fallback"


class DynTurn(BaseModel):
    """Агентская выжимка одного участка лога."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: DynId
    session_id: SessionId
    static_turn_id: TurnId
    covers_from: int = Field(ge=0)
    covers_to: int = Field(ge=0)
    text: str = Field(min_length=1)
    author: DynAuthor
    supersedes: DynId | None = None
    dyn_parent: DynId | None = None
    created_at: datetime

    @model_validator(mode="after")
    def _check(self) -> DynTurn:
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        if self.covers_to < self.covers_from:
            raise ValueError("covers_to must be >= covers_from")
        if self.supersedes == self.id:
            raise ValueError("dyn turn cannot supersede itself")
        return self
