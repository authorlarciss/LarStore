"""Цикл: tool_calls исполняются, результаты обрезаются, бюджет соблюдается."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from laragent.gateways.openai_http import GatewayError
from laragent.loop import AgentLoop, Budget
from laragent.ports import Completion, CompletionRequest, Message, ToolCall, Usage
from laragent.tools import Tool, ToolError, ToolRegistry, make_core_tools, truncate


class ScriptedGateway:
    """Отдаёт заранее заданные ответы и запоминает запросы."""

    def __init__(self, completions: list[Completion]) -> None:
        self.completions = completions
        self.requests: list[CompletionRequest] = []

    async def complete(self, request: CompletionRequest) -> Completion:
        self.requests.append(request)
        if not self.completions:
            raise AssertionError("лишний запрос к модели")
        return self.completions.pop(0)


def tool_completion(name: str, arguments: dict[str, Any], *, call_id: str = "c1") -> Completion:
    return Completion(
        tool_calls=(ToolCall(id=call_id, name=name, arguments=arguments),),
        usage=Usage(prompt_tokens=100, completion_tokens=10, total_tokens=110),
    )


def answer(text: str) -> Completion:
    return Completion(
        content=text, usage=Usage(prompt_tokens=120, completion_tokens=20, total_tokens=140)
    )


def registry_with(fn: Any, *, name: str = "echo") -> ToolRegistry:
    return ToolRegistry().add(
        Tool(name=name, description="тест", parameters={"type": "object"}, handler=fn)
    )


async def test_single_tool_then_answer() -> None:
    async def echo(args: dict[str, Any]) -> str:
        return f"эхо: {args['text']}"

    gateway = ScriptedGateway([tool_completion("echo", {"text": "привет"}), answer("готово")])
    loop = AgentLoop(gateway, registry_with(echo))
    result = await loop.run([Message(role="user", content="проверь")])

    assert result.content == "готово"
    assert result.steps == 2
    assert result.tool_calls == 1
    assert result.stop_reason == "stop"
    assert result.usage.total_tokens == 250  # 110 + 140
    tool_message = result.messages[2]
    assert tool_message.role == "tool"
    assert tool_message.content == "эхо: привет"
    assert tool_message.tool_call_id == "c1"


async def test_parallel_calls_in_one_completion() -> None:
    async def echo(args: dict[str, Any]) -> str:
        return str(args["text"])

    parallel = Completion(
        tool_calls=(
            ToolCall(id="a", name="echo", arguments={"text": "1"}),
            ToolCall(id="b", name="echo", arguments={"text": "2"}),
        ),
        usage=Usage(prompt_tokens=50, completion_tokens=5, total_tokens=55),
    )
    gateway = ScriptedGateway([parallel, answer("оба")])
    loop = AgentLoop(gateway, registry_with(echo))
    result = await loop.run([Message(role="user", content="дважды")])

    assert result.tool_calls == 2
    assert [m.content for m in result.messages if m.role == "tool"] == ["1", "2"]
    assert len(gateway.requests) == 2  # один запрос на два вызова


async def test_tool_error_becomes_result_not_crash() -> None:
    async def broken(args: dict[str, Any]) -> str:
        raise ToolError("сломалось")

    gateway = ScriptedGateway([tool_completion("echo", {}), answer("ладно")])
    loop = AgentLoop(gateway, registry_with(broken))
    result = await loop.run([Message(role="user", content="x")])
    assert "ошибка инструмента: сломалось" in result.messages[2].content
    assert result.content == "ладно"


async def test_long_result_is_truncated() -> None:
    async def big(args: dict[str, Any]) -> str:
        return "я" * 1000

    gateway = ScriptedGateway([tool_completion("echo", {}), answer("ок")])
    loop = AgentLoop(gateway, registry_with(big), tool_limit=100)
    result = await loop.run([Message(role="user", content="x")])
    content = result.messages[2].content or ""
    assert len(content) < 200
    assert "обрезано" in content


async def test_budget_max_steps() -> None:
    async def echo(args: dict[str, Any]) -> str:
        return "x"

    gateway = ScriptedGateway([tool_completion("echo", {}) for _ in range(3)])
    loop = AgentLoop(gateway, registry_with(echo), budget=Budget(max_steps=3))
    result = await loop.run([Message(role="user", content="цикл")])
    assert result.stop_reason == "max_steps"
    assert result.steps == 3


async def test_retry_only_for_retryable_status() -> None:
    class FlakyGateway:
        def __init__(self) -> None:
            self.calls = 0

        async def complete(self, request: CompletionRequest) -> Completion:
            self.calls += 1
            if self.calls == 1:
                raise GatewayError("rate limited", status=429)
            return answer("после ретрая")

    async def echo(args: dict[str, Any]) -> str:  # pragma: no cover
        return ""

    loop = AgentLoop(FlakyGateway(), registry_with(echo), retry_delay=0.0)
    result = await loop.run([Message(role="user", content="x")])
    assert result.content == "после ретрая"

    class BadRequest:
        async def complete(self, request: CompletionRequest) -> Completion:
            raise GatewayError("bad request", status=400)

    loop = AgentLoop(BadRequest(), registry_with(echo))
    with pytest.raises(GatewayError):
        await loop.run([Message(role="user", content="x")])


async def test_core_tools_run_inside_root(tmp_path: Path) -> None:
    registry = make_core_tools(tmp_path)
    assert set(registry.names()) == {"bash", "read", "write"}
    assert "ok" in await registry.call("bash", {"command": "echo ok"})
    await registry.call("write", {"path": "a.txt", "content": "привет"})
    assert await registry.call("read", {"path": "a.txt"}) == "привет"
    with pytest.raises(ToolError):
        await registry.call("read", {"path": "../выход"})


def test_truncate_keeps_head_and_tail() -> None:
    text = "a" * 100 + "b" * 100
    cut = truncate(text, 40)
    assert cut.startswith("a" * 30)
    assert cut.endswith("b" * 10)
    assert "обрезано" in cut
