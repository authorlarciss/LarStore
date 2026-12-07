"""Конфигурация хранилища: то, что лежит в `store.toml`.

Хранится отдельно от сессий, чтобы формат можно было версионировать и
мигрировать, не заглядывая внутрь каждой сессии.
"""

from __future__ import annotations

from datetime import datetime
from typing import NewType

from pydantic import BaseModel, ConfigDict, Field, model_validator

StoreId = NewType("StoreId", str)

#: Версия формата хранилища (не записи). См. ADR-0011 п.5.
STORE_SCHEMA_VERSION = 1


class StoreConfig(BaseModel):
    """Манифест хранилища."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: StoreId
    schema_version: int = Field(default=STORE_SCHEMA_VERSION, ge=1)
    created_at: datetime

    @model_validator(mode="after")
    def _check(self) -> StoreConfig:
        if self.created_at.tzinfo is None:
            raise ValueError("created_at must be timezone-aware")
        if self.schema_version > STORE_SCHEMA_VERSION:
            raise ValueError(
                f"store schema {self.schema_version} is newer than {STORE_SCHEMA_VERSION}"
            )
        return self
