"""Оболочка записи лога: то, что физически лежит в `log.jsonl`.

`payload` интерпретируется по `kind`: известные виды проверяются DTO модуля
`alpha` при чтении, неизвестные сохраняются как есть. Так формат остаётся
forward-compatible, а не «пропускаем незнакомое».
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

#: Текущая версия схемы записи. Поднимается при несовместимом изменении.
SCHEMA_VERSION = 1


class Kind(StrEnum):
    """Вид записи в логе."""

    SESSION_CREATED = "session_created"
    TURN_USER = "turn_user"
    TURN_AGENT = "turn_agent"
    EVENT = "event"
    DYN = "dyn"
    PIN = "pin"
    EFFECT = "effect"
    ATTACHMENT = "attachment"
    REQUEST = "request"
    LEASE = "lease"
    ERROR = "error"


#: Виды записей, содержащих турн.
TURN_KINDS: frozenset[Kind] = frozenset({Kind.TURN_USER, Kind.TURN_AGENT})


class LogRecord(BaseModel):
    """Одна строка лога."""

    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    schema_version: int = Field(default=SCHEMA_VERSION, ge=1, alias="schema")
    seq: int = Field(ge=1)
    at: datetime
    kind: Kind
    payload: dict[str, Any]

    @model_validator(mode="after")
    def _check(self) -> LogRecord:
        if self.at.tzinfo is None:
            raise ValueError("at must be timezone-aware")
        if self.schema_version > SCHEMA_VERSION:
            raise ValueError(f"record schema {self.schema_version} is newer than {SCHEMA_VERSION}")
        return self
