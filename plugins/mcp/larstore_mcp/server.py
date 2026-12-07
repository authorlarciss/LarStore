"""MCP-сервер: тонкая оболочка над `tools.py`.

Протокол подключается лениво: тесты инструментов не тянут SDK, а сервер
запускается только там, где `mcp` установлен.

Запуск (stdio)::

    LARSTORE_ROOT=~/.local/share/lar \\
    LARSTORE_SESSION=s_abc \\
    LARSTORE_CLIENT=agent-1 \\
    python -m larstore_mcp
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from larstore.psi.contracts.alpha import ClientId, SessionId
from larstore.psi.contracts.delta import open_store, open_summaries
from larstore_mcp.tools import Context

DEFAULT_ROOT = Path.home() / ".local" / "share" / "lar"


def build_context_from_env() -> Context:
    """Собрать контекст инструментов из переменных окружения."""
    root = Path(os.environ.get("LARSTORE_ROOT", DEFAULT_ROOT)).expanduser()
    client = os.environ.get("LARSTORE_CLIENT", f"mcp-{os.getpid()}")
    session = os.environ.get("LARSTORE_SESSION")
    return Context(
        store=open_store(root),
        summaries=open_summaries(root),
        client_id=ClientId(client),
        journal=root / "mcp" / "requests.jsonl",
        session_id=SessionId(session) if session else None,
    )


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "context_build",
        "description": "Собрать контекст сессии: промпт и его отпечаток frame_id.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "task": {"type": "string", "description": "текущая задача"},
                "session": {"type": "string"},
                "tools": {"type": "string"},
                "identity": {"type": "string"},
                "window": {"type": "integer", "default": 20},
                "tip": {"type": "string", "description": "турн, до которого строить линию"},
            },
            "required": ["task"],
        },
    },
    {
        "name": "turn_add",
        "description": "Записать турн. Повтор с тем же request_id безопасен.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "author": {"type": "string", "enum": ["user", "agent"], "default": "user"},
                "parent_id": {"type": "string"},
                "frame_id": {"type": "string"},
                "request_id": {"type": "string"},
                "session": {"type": "string"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "note",
        "description": "Заменить выжимку турна своей версией (2–3 строки).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "turn_id": {"type": "string"},
                "text": {"type": "string"},
                "request_id": {"type": "string"},
                "session": {"type": "string"},
            },
            "required": ["turn_id", "text"],
        },
    },
    {
        "name": "pin_add",
        "description": "Добавить пин — правило, которое обязано пережить сжатие.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "supersedes": {"type": "string"},
                "request_id": {"type": "string"},
                "session": {"type": "string"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "attach",
        "description": "Привязать или отвязать выжимку перед сообщением.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "summary_id": {"type": "string"},
                "before_turn": {"type": "string"},
                "detach": {"type": "boolean", "default": False},
                "request_id": {"type": "string"},
                "session": {"type": "string"},
            },
            "required": ["summary_id", "before_turn"],
        },
    },
    {
        "name": "summary_make",
        "description": "Собрать промпт для выжимки диапазона (без раннера — сухой прогон).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "turns": {"type": "array", "items": {"type": "string"}},
                "ratio": {"type": "number"},
                "request_id": {"type": "string"},
                "session": {"type": "string"},
            },
            "required": ["turns"],
        },
    },
]


async def call_tool(name: str, arguments: dict[str, Any], context: Context) -> dict[str, Any]:
    """Выполнить инструмент по имени (без протокола — удобно тестировать)."""
    from larstore_mcp import tools

    handler = tools.TOOLS.get(name)
    if handler is None:
        raise ValueError(f"unknown tool: {name}")
    result: dict[str, Any] = await handler(context, **arguments)
    return result


def serve() -> None:
    """Запустить stdio-сервер MCP (требует установленный пакет `mcp` 2.x)."""
    import json
    from typing import Any as _Any

    from mcp.server.mcpserver import MCPServer

    server: MCPServer = MCPServer(
        "larstore",
        instructions=(
            "Память агента: собери контекст (context_build), запиши свой ответ "
            "(turn_add), сожми прошлый турн (note), зафиксируй правило (pin_add)."
        ),
    )
    context = build_context_from_env()

    async def _call(name: str, arguments: dict[str, _Any]) -> str:
        """Вызов инструмента: доменные ошибки возвращаются как данные, не как падение."""
        from larstore_mcp.tools import LeaseTakenError, ToolUsageError

        try:
            result = await call_tool(name, arguments, context)
        except (LeaseTakenError, ToolUsageError, KeyError, ValueError) as error:
            return json.dumps(
                {"error": str(error), "type": type(error).__name__}, ensure_ascii=False
            )
        return json.dumps(result, ensure_ascii=False)

    @server.tool(description="Собрать контекст сессии: промпт и отпечаток frame_id.")
    async def context_build(
        task: str,
        session: str | None = None,
        tools: str = "",
        identity: str = "",
        window: int = 20,
        tip: str | None = None,
    ) -> str:
        return await _call(
            "context_build",
            {
                "task": task,
                "session": session,
                "tools": tools,
                "identity": identity,
                "window": window,
                "tip": tip,
            },
        )

    @server.tool(description="Записать турн. Повтор с тем же request_id безопасен.")
    async def turn_add(
        text: str,
        author: str = "user",
        parent_id: str | None = None,
        frame_id: str | None = None,
        request_id: str | None = None,
        session: str | None = None,
    ) -> str:
        return await _call(
            "turn_add",
            {
                "text": text,
                "author": author,
                "parent_id": parent_id,
                "frame_id": frame_id,
                "request_id": request_id,
                "session": session,
            },
        )

    @server.tool(description="Заменить выжимку турна своей версией (2–3 строки).")
    async def note(
        turn_id: str,
        text: str,
        request_id: str | None = None,
        session: str | None = None,
    ) -> str:
        return await _call(
            "note",
            {"turn_id": turn_id, "text": text, "request_id": request_id, "session": session},
        )

    @server.tool(description="Добавить пин — правило, которое обязано пережить сжатие.")
    async def pin_add(
        text: str,
        supersedes: str | None = None,
        request_id: str | None = None,
        session: str | None = None,
    ) -> str:
        return await _call(
            "pin_add",
            {"text": text, "supersedes": supersedes, "request_id": request_id, "session": session},
        )

    @server.tool(description="Привязать или отвязать выжимку перед сообщением.")
    async def attach(
        summary_id: str,
        before_turn: str,
        detach: bool = False,
        request_id: str | None = None,
        session: str | None = None,
    ) -> str:
        return await _call(
            "attach",
            {
                "summary_id": summary_id,
                "before_turn": before_turn,
                "detach": detach,
                "request_id": request_id,
                "session": session,
            },
        )

    @server.tool(description="Собрать промпт для выжимки диапазона (сухой прогон).")
    async def summary_make(
        turns: list[str],
        ratio: float | None = None,
        request_id: str | None = None,
        session: str | None = None,
    ) -> str:
        return await _call(
            "summary_make",
            {"turns": turns, "ratio": ratio, "request_id": request_id, "session": session},
        )

    server.run("stdio")


__all__ = ["TOOL_SCHEMAS", "build_context_from_env", "call_tool", "serve"]
