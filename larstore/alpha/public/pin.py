"""Пин: непреходящий факт сессии, который не должен теряться при сжатии.

Записи append-only: отмена выражается полем `supersedes` у новой записи
(ADR-0014), а не переписыванием старой. В контексте пины стоят в хвосте,
перед задачей.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import NewType

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .session import SessionId

PinId = NewType("PinId", str)


class PinAuthor(StrEnum):
    """Кто добавил пин."""

    USER = "user"
    AGENT = "agent"


class Pin(BaseModel):
    """Одна запись пина."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: PinId
    session_id: SessionId
    text: str = Field(min_length=1)
    author: PinAuthor = PinAuthor.USER
    supersedes: PinId | None = None
    created_at: datetime

    @model_validator(mode="after")
    def _check(self) -> Pin:
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        if self.supersedes == self.id:
            raise ValueError("pin cannot supersede itself")
        return self
