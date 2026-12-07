"""Lease: право записи в сессию, выданное одному клиенту.

Чтение (`open`) доступно всем, запись — только держателю lease. Продление —
heartbeat; протухший lease можно перехватить, но перехват фиксируется в логе
событием `taken_over` (ADR-0012).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import NewType

from pydantic import BaseModel, ConfigDict, Field, model_validator

ClientId = NewType("ClientId", str)


class LeaseEvent(StrEnum):
    """Событие захвата, попадающее в лог (ADR-0012)."""

    ACQUIRED = "acquired"
    HEARTBEAT = "heartbeat"
    RELEASED = "released"
    TAKEN_OVER = "taken_over"


class Lease(BaseModel):
    """Захват сессии клиентом."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    client_id: ClientId
    host: str = Field(min_length=1)
    pid: int = Field(gt=0)
    acquired_at: datetime
    heartbeat_at: datetime
    ttl_seconds: int = Field(gt=0)

    @model_validator(mode="after")
    def _check(self) -> Lease:
        if self.acquired_at.tzinfo is None or self.heartbeat_at.tzinfo is None:
            raise ValueError("lease timestamps must be timezone-aware")
        if self.heartbeat_at < self.acquired_at:
            raise ValueError("heartbeat cannot precede acquisition")
        return self
