"""Порты агентского цикла: сообщения, инструменты, завершение.

Никаких зависимостей от провайдера: адаптеры живут в `laragent.gateways`.
`tool_calls.arguments` здесь уже разобранный словарь — сырую строку JSON
разбирает адаптер (у DeepSeek она приходит строкой, см. PROBE-provider.md).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """Описание инструмента, уходящее модели."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ToolCall:
    """Вызов инструмента моделью."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Message:
    """Сообщение диалога."""

    role: str
    content: str | None = None
    tool_call_id: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    name: str | None = None


@dataclass(frozen=True, slots=True)
class Usage:
    """Расход токенов: кеш виден отдельно, им измеряется экономия."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cached_tokens: int = 0

    @property
    def cache_ratio(self) -> float:
        """Доля промпта, попавшая в кеш (0…1)."""
        return self.cached_tokens / self.prompt_tokens if self.prompt_tokens else 0.0


@dataclass(frozen=True, slots=True)
class Completion:
    """Ответ модели."""

    content: str | None = None
    reasoning: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage = field(default_factory=Usage)
    finish_reason: str | None = None


@dataclass(frozen=True, slots=True)
class CompletionRequest:
    """Запрос к модели."""

    messages: Sequence[Message]
    tools: Sequence[ToolSpec] = ()
    model: str = "deepseek-flash"
    max_tokens: int | None = None
    temperature: float | None = None


class IModelGateway(Protocol):
    """Порт доступа к модели: единственная зависимость цикла."""

    async def complete(self, request: CompletionRequest) -> Completion: ...
