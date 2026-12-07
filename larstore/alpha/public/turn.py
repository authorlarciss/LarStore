"""Турн: один промпт или один ответ; узел графа сессии.

Граф строится по `parent_id`, а `branch` — индекс среди детей одного родителя.
Регенерация и правка промпта не переписывают турн, а добавляют ребёнка
(`branch + 1`), поэтому порядок в графе — путь ветки, а не время.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import NewType

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .session import SessionId

TurnId = NewType("TurnId", str)


class TurnAuthor(StrEnum):
    """Кто автор турна."""

    USER = "user"
    AGENT = "agent"


class Turn(BaseModel):
    """Запись турна.

    `frame_id` есть только у ответа агента: он фиксирует, из какого контекста
    получен ответ (ADR-0013). У промпта пользователя его быть не может.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: TurnId
    session_id: SessionId
    author: TurnAuthor
    text: str = Field(min_length=1)
    parent_id: TurnId | None = None
    branch: int = Field(default=0, ge=0)
    frame_id: str | None = None
    created_at: datetime

    @model_validator(mode="after")
    def _check(self) -> Turn:
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        if self.parent_id == self.id:
            raise ValueError("turn cannot be its own parent")
        if self.author is TurnAuthor.AGENT and self.frame_id is None:
            raise ValueError("agent turn requires frame_id")
        if self.author is TurnAuthor.USER and self.frame_id is not None:
            raise ValueError("user turn cannot carry frame_id")
        return self
