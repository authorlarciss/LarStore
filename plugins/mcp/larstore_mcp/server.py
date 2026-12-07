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
    return await handler(context, **arguments)


def serve() -> None:
    """Запустить stdio-сервер MCP (требует установленный пакет `mcp`)."""
    import anyio
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import TextContent, Tool

    server: Server = Server("larstore")
    context = build_context_from_env()

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        return [Tool(**schema) for schema in TOOL_SCHEMAS]

    @server.call_tool()
    async def handle_call(name: str, arguments: dict[str, Any]) -> list[TextContent]:
        import json

        result = await call_tool(name, arguments, context)
        return [TextContent(type="text", text=json.dumps(result, ensure_ascii=False))]

    async def main() -> None:
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())

    anyio.run(main)


__all__ = ["TOOL_SCHEMAS", "build_context_from_env", "call_tool", "serve"]
