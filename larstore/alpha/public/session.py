"""Сессия и её манифест.

Манифест — единственное место, где хранятся параметры сессии (роль, каталог,
режим контекста). Он читается целиком при открытии, поэтому остаётся плоским
и неизменяемым: смена режима или каталога — это новая сессия, а не правка
манифеста.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import NewType

from pydantic import BaseModel, ConfigDict, Field, model_validator

SessionId = NewType("SessionId", str)


class ContextMode(StrEnum):
    """Режим контекста, выбранный при создании сессии (ADR-0027 HermesLar)."""

    DYNAMIC = "dynamic"
    STATIC = "static"


class Budget(BaseModel):
    """Пределы, после которых сессия требует ротации."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    turns: int | None = Field(default=None, ge=1)
    tokens_in: int | None = Field(default=None, ge=1)
    minutes: int | None = Field(default=None, ge=1)


class Session(BaseModel):
    """Манифест сессии: что это за работа и в каких рамках."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: SessionId
    role: str = Field(min_length=1)
    cwd: str = Field(min_length=1)
    project: str | None = None
    context_mode: ContextMode = ContextMode.DYNAMIC
    parent_session: SessionId | None = None
    budget: Budget | None = None
    created_at: datetime

    @model_validator(mode="after")
    def _check(self) -> Session:
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        if self.context_mode is ContextMode.STATIC and self.parent_session is not None:
            raise ValueError("static session cannot inherit another session")
        return self
