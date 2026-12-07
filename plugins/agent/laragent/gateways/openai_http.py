"""Адаптер OpenAI-совместимого эндпоинта (DeepSeek).

Факты, на которых построен парсинг (см. `lambda/PROBE-provider.md`):

- `tool_calls[].function.arguments` приходит **строкой** JSON;
- в сообщении ассистента бывает `reasoning_content` — при отправке истории его
  не копируем (провайдер не обязан принимать поле в запросе);
- `usage` содержит `prompt_cache_hit_tokens` / `prompt_cache_miss_tokens`;
- `Retry-After` не приходит, ошибки различаем по коду.

Модель по умолчанию — `deepseek-flash`: по договору ключи резолвят только её.
Чужое имя модели отклоняется до сетевого запроса, а не после.
"""

from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable
from typing import Any

from laragent.ports import Completion, CompletionRequest, Message, ToolCall, ToolSpec, Usage

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"
#: Модели, разрешённые договором. Расширять только осознанно.
ALLOWED_MODELS: frozenset[str] = frozenset({DEFAULT_MODEL})

#: Транспорт: (путь, тело) → разобранный JSON. Подменяется в тестах.
Transport = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]


class GatewayError(RuntimeError):
    """Ошибка провайдера: код и текст сохраняются для ретраев и диагностики."""

    def __init__(self, message: str, *, status: int | None = None, kind: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.kind = kind


class ModelNotAllowedError(GatewayError):
    """Модель запрещена договором — запрос даже не уходит."""


def _message_payload(message: Message) -> dict[str, Any]:
    payload: dict[str, Any] = {"role": message.role}
    if message.content is not None:
        payload["content"] = message.content
    if message.name:
        payload["name"] = message.name
    if message.tool_call_id:
        payload["tool_call_id"] = message.tool_call_id
    if message.tool_calls:
        payload["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": json.dumps(call.arguments, ensure_ascii=False),
                },
            }
            for call in message.tool_calls
        ]
    return payload


def _tool_payload(tool: ToolSpec) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters,
        },
    }


def parse_tool_arguments(raw: str) -> dict[str, Any]:
    """Разобрать `arguments`: провайдер отдаёт JSON-строку."""
    try:
        parsed = json.loads(raw or "{}")
    except json.JSONDecodeError as error:
        raise GatewayError(f"tool arguments is not valid JSON: {error}") from error
    if not isinstance(parsed, dict):
        raise GatewayError("tool arguments must be a JSON object")
    return parsed


def parse_completion(payload: dict[str, Any]) -> Completion:
    """Разобрать ответ провайдера в `Completion`."""
    if "error" in payload:
        error = payload["error"]
        message = error.get("message") if isinstance(error, dict) else str(error)
        kind = error.get("type") if isinstance(error, dict) else None
        raise GatewayError(str(message), kind=kind)
    choices = payload.get("choices") or []
    if not choices:
        raise GatewayError("response has no choices")
    choice = choices[0]
    message = choice.get("message") or {}
    calls = tuple(
        ToolCall(
            id=str(call.get("id") or ""),
            name=str((call.get("function") or {}).get("name") or ""),
            arguments=parse_tool_arguments((call.get("function") or {}).get("arguments") or "{}"),
        )
        for call in (message.get("tool_calls") or [])
    )
    usage = payload.get("usage") or {}
    return Completion(
        content=message.get("content"),
        reasoning=message.get("reasoning_content"),
        tool_calls=calls,
        usage=Usage(
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            total_tokens=int(usage.get("total_tokens") or 0),
            cached_tokens=int(usage.get("prompt_cache_hit_tokens") or 0),
        ),
        finish_reason=choice.get("finish_reason"),
    )


async def _urllib_transport(base_url: str, api_key: str, timeout: float) -> Transport:
    def call(path: str, body: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            base_url.rstrip("/") + path,
            data=json.dumps(body).encode(),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                parsed_body: dict[str, Any] = json.loads(response.read().decode())
                data = parsed_body
        except urllib.error.HTTPError as error:
            detail = error.read().decode()
            try:
                parsed = json.loads(detail)
            except json.JSONDecodeError:
                raise GatewayError(detail[:300], status=error.code) from error
            message = (parsed.get("error") or {}).get("message") or detail[:300]
            raise GatewayError(str(message), status=error.code) from error
        return data

    async def transport(path: str, body: dict[str, Any]) -> dict[str, Any]:
        return await asyncio.to_thread(call, path, body)

    return transport


class OpenAIHTTPGateway:
    """Мост к модели: единственное место, знающее про HTTP и провайдера."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = DEFAULT_BASE_URL,
        model: str = DEFAULT_MODEL,
        allowed_models: frozenset[str] = ALLOWED_MODELS,
        allow_any_model: bool = False,
        timeout: float = 120.0,
        transport: Transport | None = None,
    ) -> None:
        if not allow_any_model and model not in allowed_models:
            raise ModelNotAllowedError(
                f"model {model!r} не разрешена договором; разрешены: {sorted(allowed_models)}"
            )
        self._model = model
        self._allowed = allowed_models
        self._allow_any = allow_any_model
        self._timeout = timeout
        self._transport = transport
        self._api_key = api_key
        self._base_url = base_url

    async def complete(self, request: CompletionRequest) -> Completion:
        """Отправить запрос и вернуть разобранный ответ."""
        if not self._allow_any and request.model not in self._allowed:
            raise ModelNotAllowedError(f"model {request.model!r} не разрешена договором")
        body: dict[str, Any] = {
            "model": request.model,
            "messages": [_message_payload(message) for message in request.messages],
            "stream": False,
        }
        if request.tools:
            body["tools"] = [_tool_payload(tool) for tool in request.tools]
        if request.max_tokens is not None:
            body["max_tokens"] = request.max_tokens
        if request.temperature is not None:
            body["temperature"] = request.temperature

        transport = self._transport
        if transport is None:
            transport = await _urllib_transport(self._base_url, self._api_key, self._timeout)
        payload = await transport("/chat/completions", body)
        return parse_completion(payload)

    @property
    def model(self) -> str:
        """Модель, с которой настроен шлюз."""
        return self._model


__all__ = [
    "ALLOWED_MODELS",
    "DEFAULT_BASE_URL",
    "DEFAULT_MODEL",
    "GatewayError",
    "ModelNotAllowedError",
    "OpenAIHTTPGateway",
    "Transport",
    "parse_completion",
    "parse_tool_arguments",
]
