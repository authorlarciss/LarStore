"""Агентский цикл: `prompt → tool_calls → результаты → …`.

Харнесс здесь не участвует: цикл сам решает, когда турн закончен, сам режет
результаты инструментов и сам считает бюджет. Провайдер известен только
адаптеру (`laragent.gateways`).

Правила (из `lambda/PROBE-provider.md`):
- `max_tokens` по умолчанию не меньше 1024: лимит считает рассуждение + ответ;
- пустой `content` при `finish_reason='stop'` — валидный ответ;
- повторяем только 429/5xx: 400 не станет успешным от повтора.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field

from laragent.gateways.openai_http import GatewayError
from laragent.ports import Completion, CompletionRequest, IModelGateway, Message, ToolCall, Usage
from laragent.tools import ToolError, ToolRegistry, truncate

#: Минимальный дефолт: меньше — модель тратит всё на рассуждение.
DEFAULT_MAX_TOKENS = 1024
#: Обрезка результата инструмента (символов).
DEFAULT_TOOL_LIMIT = 4000
#: Коды, при которых повтор осмыслен.
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


@dataclass(frozen=True, slots=True)
class Budget:
    """Пределы турна."""

    max_steps: int = 12
    max_total_tokens: int | None = None
    max_tokens_per_request: int = DEFAULT_MAX_TOKENS


@dataclass(frozen=True, slots=True)
class LoopResult:
    """Итог турна."""

    content: str
    messages: tuple[Message, ...]
    steps: int
    tool_calls: int
    usage: Usage
    stop_reason: str


@dataclass
class _Accumulator:
    usage: Usage = field(default_factory=Usage)

    def add(self, usage: Usage) -> None:
        self.usage = Usage(
            prompt_tokens=self.usage.prompt_tokens + usage.prompt_tokens,
            completion_tokens=self.usage.completion_tokens + usage.completion_tokens,
            total_tokens=self.usage.total_tokens + usage.total_tokens,
            cached_tokens=self.usage.cached_tokens + usage.cached_tokens,
        )


class AgentLoop:
    """Цикл над портом модели и реестром инструментов."""

    def __init__(
        self,
        gateway: IModelGateway,
        registry: ToolRegistry,
        *,
        budget: Budget | None = None,
        tool_limit: int = DEFAULT_TOOL_LIMIT,
        retries: int = 3,
        retry_delay: float = 0.5,
    ) -> None:
        self._gateway = gateway
        self._registry = registry
        self._budget = budget or Budget()
        self._tool_limit = tool_limit
        self._retries = retries
        self._retry_delay = retry_delay

    async def run(
        self,
        messages: Sequence[Message],
        *,
        model: str = "deepseek-flash",
        temperature: float | None = None,
    ) -> LoopResult:
        """Выполнить турн до ответа без tool_calls или до исчерпания бюджета."""
        history: list[Message] = list(messages)
        tools = self._registry.specs()
        accumulator = _Accumulator()
        calls_made = 0

        for step in range(1, self._budget.max_steps + 1):
            request = CompletionRequest(
                messages=tuple(history),
                tools=tools,
                model=model,
                max_tokens=self._budget.max_tokens_per_request,
                temperature=temperature,
            )
            completion = await self._complete(request)
            accumulator.add(completion.usage)

            if not completion.tool_calls:
                history.append(Message(role="assistant", content=completion.content or ""))
                return LoopResult(
                    content=completion.content or "",
                    messages=tuple(history),
                    steps=step,
                    tool_calls=calls_made,
                    usage=accumulator.usage,
                    stop_reason="stop",
                )

            history.append(
                Message(
                    role="assistant",
                    content=completion.content or None,
                    tool_calls=completion.tool_calls,
                )
            )
            for call in completion.tool_calls:
                calls_made += 1
                history.append(await self._tool_message(call))

            if (
                self._budget.max_total_tokens is not None
                and accumulator.usage.total_tokens > self._budget.max_total_tokens
            ):
                return LoopResult(
                    content="",
                    messages=tuple(history),
                    steps=step,
                    tool_calls=calls_made,
                    usage=accumulator.usage,
                    stop_reason="budget",
                )

        return LoopResult(
            content="",
            messages=tuple(history),
            steps=self._budget.max_steps,
            tool_calls=calls_made,
            usage=accumulator.usage,
            stop_reason="max_steps",
        )

    async def _complete(self, request: CompletionRequest) -> Completion:
        """Запрос с ретраями только по «повторяемым» кодам."""
        last: GatewayError | None = None
        for attempt in range(self._retries):
            try:
                return await self._gateway.complete(request)
            except GatewayError as error:
                if error.status not in RETRY_STATUSES:
                    raise
                last = error
                await asyncio.sleep(self._retry_delay * (2**attempt))
        raise last if last is not None else RuntimeError("gateway failed without error")

    async def _tool_message(self, call: ToolCall) -> Message:
        """Исполнить вызов и превратить его в сообщение для модели."""
        try:
            text = await self._registry.call(call.name, call.arguments)
        except ToolError as error:
            text = f"ошибка инструмента: {error}"
        except Exception as error:  # инструмент не должен ронять турн
            text = f"ошибка исполнения: {type(error).__name__}: {error}"
        return Message(
            role="tool",
            tool_call_id=call.id,
            name=call.name,
            content=truncate(text, self._tool_limit),
        )
