"""Адаптер провайдера: разбор ответа, запрет модели, ошибки.

Ответы взяты из реального пробника (`eta/probe_provider.py`): аргументы
инструментов — строка JSON, usage содержит поля кеша. Это фиксируется тестами,
чтобы адаптер не «починился» в сторону удобства и не сломался на живом API.
"""

from __future__ import annotations

from typing import Any

import pytest
from laragent.gateways.openai_http import (
    GatewayError,
    ModelNotAllowedError,
    OpenAIHTTPGateway,
    parse_completion,
    parse_tool_arguments,
)
from laragent.ports import CompletionRequest, Message, ToolCall, ToolSpec

#: Форма ответа DeepSeek: `arguments` — строка, есть `reasoning_content`.
TOOL_RESPONSE: dict[str, Any] = {
    "choices": [
        {
            "message": {
                "role": "assistant",
                "content": "",
                "reasoning_content": "нужно узнать погоду",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "get_weather", "arguments": '{"city": "Москва"}'},
                    },
                    {
                        "id": "call_2",
                        "type": "function",
                        "function": {"name": "get_weather", "arguments": '{"city": "Казань"}'},
                    },
                ],
            },
            "finish_reason": "tool_calls",
        }
    ],
    "usage": {
        "prompt_tokens": 4038,
        "completion_tokens": 12,
        "total_tokens": 4050,
        "prompt_cache_hit_tokens": 3840,
        "prompt_cache_miss_tokens": 198,
    },
}


def test_parse_tool_calls_and_cache_usage() -> None:
    completion = parse_completion(TOOL_RESPONSE)
    assert [call.name for call in completion.tool_calls] == ["get_weather", "get_weather"]
    assert completion.tool_calls[0].arguments == {"city": "Москва"}
    assert completion.reasoning == "нужно узнать погоду"
    assert completion.finish_reason == "tool_calls"
    assert completion.usage.cached_tokens == 3840
    assert completion.usage.cache_ratio == pytest.approx(0.9510, abs=1e-3)


def test_arguments_must_be_json_object() -> None:
    with pytest.raises(GatewayError):
        parse_tool_arguments("{not json")
    with pytest.raises(GatewayError):
        parse_tool_arguments("[1, 2]")
    assert parse_tool_arguments("") == {}


def test_provider_error_becomes_gateway_error() -> None:
    with pytest.raises(GatewayError) as error:
        parse_completion(
            {
                "error": {
                    "message": "The supported API model names are ...",
                    "type": "invalid_request",
                }
            }
        )
    assert error.value.kind == "invalid_request"
    with pytest.raises(GatewayError):
        parse_completion({"choices": []})


def test_only_allowed_model_is_accepted() -> None:
    with pytest.raises(ModelNotAllowedError):
        OpenAIHTTPGateway(api_key="k", model="deepseek-v4-pro")
    gateway = OpenAIHTTPGateway(api_key="k")
    assert gateway.model == "deepseek-flash"
    OpenAIHTTPGateway(api_key="k", model="anything", allow_any_model=True)


async def test_complete_sends_expected_payload() -> None:
    captured: dict[str, Any] = {}

    async def transport(path: str, body: dict[str, Any]) -> dict[str, Any]:
        captured["path"] = path
        captured["body"] = body
        return TOOL_RESPONSE

    gateway = OpenAIHTTPGateway(api_key="k", transport=transport)
    completion = await gateway.complete(
        CompletionRequest(
            messages=[
                Message(role="user", content="погода?"),
                Message(
                    role="assistant",
                    tool_calls=(
                        # повторная отправка вызова: аргументы уходят строкой
                        ToolCall(id="c1", name="get_weather", arguments={"city": "Москва"}),
                    ),
                ),
                Message(role="tool", tool_call_id="c1", content="+3"),
            ],
            tools=[
                ToolSpec(name="get_weather", description="Погода", parameters={"type": "object"})
            ],
            max_tokens=256,
        )
    )
    assert captured["path"] == "/chat/completions"
    body = captured["body"]
    assert body["model"] == "deepseek-flash"
    assert body["stream"] is False
    assert body["tools"][0]["function"]["name"] == "get_weather"
    # контракт: аргументы инструмента в запросе — строка JSON
    assert body["messages"][1]["tool_calls"][0]["function"]["arguments"] == '{"city": "Москва"}'
    assert body["messages"][2]["tool_call_id"] == "c1"
    assert completion.tool_calls[0].arguments == {"city": "Москва"}


async def test_request_model_is_guarded_too() -> None:
    async def transport(path: str, body: dict[str, Any]) -> dict[str, Any]:  # pragma: no cover
        raise AssertionError("запрос не должен уходить")

    gateway = OpenAIHTTPGateway(api_key="k", transport=transport)
    with pytest.raises(ModelNotAllowedError):
        await gateway.complete(
            CompletionRequest(messages=[Message(role="user", content="x")], model="other")
        )
