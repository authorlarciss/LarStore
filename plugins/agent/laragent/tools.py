"""Реестр инструментов: схемы и исполнение в одном месте.

Схемы стабильны и принадлежат нам (а не харнессу) — это условие кеша префикса:
любое изменение описания инструмента меняет префикс у всех сессий.

Инструменты работают только внутри заданного корня: выход за него — ошибка,
а не «предупреждение».
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from laragent.ports import ToolSpec

Handler = Callable[[dict[str, Any]], Awaitable[str]]


class ToolError(RuntimeError):
    """Ошибка исполнения инструмента: возвращается модели как результат."""


@dataclass(frozen=True, slots=True)
class Tool:
    """Инструмент: имя, схема и обработчик."""

    name: str
    description: str
    parameters: dict[str, Any]
    handler: Handler

    def spec(self) -> ToolSpec:
        return ToolSpec(name=self.name, description=self.description, parameters=self.parameters)


class ToolRegistry:
    """Набор инструментов, доступных циклу."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def add(self, tool: Tool) -> ToolRegistry:
        if tool.name in self._tools:
            raise ValueError(f"tool already registered: {tool.name}")
        self._tools[tool.name] = tool
        return self

    def specs(self) -> tuple[ToolSpec, ...]:
        return tuple(tool.spec() for tool in self._tools.values())

    def names(self) -> tuple[str, ...]:
        return tuple(self._tools)

    async def call(self, name: str, arguments: dict[str, Any]) -> str:
        tool = self._tools.get(name)
        if tool is None:
            raise ToolError(f"unknown tool: {name}")
        return await tool.handler(arguments)


def _inside(root: Path, raw: str) -> Path:
    path = (root / raw).resolve()
    if root not in path.parents and path != root:
        raise ToolError(f"путь вне рабочего каталога: {raw}")
    return path


def make_core_tools(root: Path, *, timeout: float = 60.0) -> ToolRegistry:
    """Три базовых инструмента: bash, read, write внутри `root`."""
    base = root.resolve()

    async def bash(args: dict[str, Any]) -> str:
        command = str(args.get("command") or "").strip()
        if not command:
            raise ToolError("пустая команда")
        process = await asyncio.create_subprocess_shell(
            command,
            cwd=base,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(process.communicate(), timeout=timeout)
        except TimeoutError:
            process.kill()
            await process.wait()
            raise ToolError(f"команда прервана по таймауту {timeout}s") from None
        text = out.decode(errors="replace").rstrip()
        return f"exit={process.returncode}\n{text}" if text else f"exit={process.returncode}"

    async def read(args: dict[str, Any]) -> str:
        path = _inside(base, str(args.get("path") or ""))
        if not path.is_file():
            raise ToolError(f"файла нет: {args.get('path')}")
        return path.read_text(encoding="utf-8", errors="replace")

    async def write(args: dict[str, Any]) -> str:
        path = _inside(base, str(args.get("path") or ""))
        content = str(args.get("content") or "")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return f"записано: {path.relative_to(base)} ({len(content)} символов)"

    registry = ToolRegistry()
    registry.add(
        Tool(
            name="bash",
            description="Выполнить команду оболочки в рабочем каталоге",
            parameters={
                "type": "object",
                "properties": {"command": {"type": "string"}},
                "required": ["command"],
            },
            handler=bash,
        )
    )
    registry.add(
        Tool(
            name="read",
            description="Прочитать текстовый файл",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            handler=read,
        )
    )
    registry.add(
        Tool(
            name="write",
            description="Записать текстовый файл",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                "required": ["path", "content"],
            },
            handler=write,
        )
    )
    return registry


def truncate(text: str, limit: int) -> str:
    """Обрезать результат инструмента: жирный вывод платится до конца сессии."""
    if len(text) <= limit:
        return text
    head = limit * 3 // 4
    tail = limit - head
    return f"{text[:head]}\n… [обрезано {len(text) - limit} символов] …\n{text[-tail:]}"


def result_payload(text: str) -> str:
    """Результат инструмента как строка (единая форма для истории)."""
    return json.dumps(text, ensure_ascii=False) if "\x00" in text else text
