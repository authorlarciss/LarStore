"""Эффект: необратимое или откатываемое изменение, независимое от контекста.

Регенерация ответа не отменяет запись файла и не возвращает удалённый.
Поэтому эффекты живут в логе отдельным видом записи, а `undo_ref` указывает,
на что опираться при откате (коммит, снапшот). Нет опоры — эффект
объявляется необратимым явно.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import NewType

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .session import SessionId

EffectId = NewType("EffectId", str)


class EffectKind(StrEnum):
    """Что именно изменилось в мире."""

    WRITE = "write"
    DELETE = "delete"
    EXEC = "exec"


class Effect(BaseModel):
    """Запись эффекта. Состояние (`open`/`reverted`) выводится, не хранится."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: EffectId
    session_id: SessionId
    kind: EffectKind
    path: str = Field(min_length=1)
    hash: str | None = None
    undo_ref: str | None = None
    irreversible: bool = False
    created_at: datetime

    @model_validator(mode="after")
    def _check(self) -> Effect:
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        if self.irreversible and self.undo_ref is not None:
            raise ValueError("irreversible effect cannot carry undo_ref")
        if self.kind is EffectKind.WRITE and self.undo_ref is None and not self.irreversible:
            raise ValueError("write effect requires undo_ref or irreversible=True")
        return self
