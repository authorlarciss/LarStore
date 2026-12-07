"""Каноническая сборка контекста (`ctx-1`, ADR-0013).

Одинаковый вход обязан давать байт-идентичный выход: иначе кеш префикса
бессмысленен, а `frame_id` перестаёт что-либо значить. Поэтому здесь нет
времени, случайных значений и разных порядков — только фиксированные блоки.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from larstore.psi.contracts.alpha import Assembled

#: Версия канонической сериализации контекста: принадлежность оператора.
CONTEXT_FORMAT_VERSION = "ctx-1"

#: Заголовки блоков. Меняются только вместе с `CONTEXT_FORMAT_VERSION`.
HEADER = "# " + CONTEXT_FORMAT_VERSION
SECTION_TOOLS = "## tools"
SECTION_IDENTITY = "## identity"
SECTION_HISTORY = "## history"
SECTION_EFFECTS = "## effects"
SECTION_PINS = "## pins"
SECTION_TASK = "## task"


def _render_list(items: Sequence[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


def canonical(
    *,
    tools: str,
    identity: str,
    history: Sequence[str],
    effects: Sequence[str],
    pins: Sequence[str],
    task: str,
) -> str:
    """Канонический текст промпта: голова → история → эффекты → пины → задача."""
    blocks = [
        HEADER,
        SECTION_TOOLS,
        tools.strip(),
        SECTION_IDENTITY,
        identity.strip(),
        SECTION_HISTORY,
        _render_list([item.strip() for item in history]),
        SECTION_EFFECTS,
        _render_list([item.strip() for item in effects]),
        SECTION_PINS,
        _render_list([item.strip() for item in pins]),
        SECTION_TASK,
        task.strip(),
    ]
    return "\n".join(blocks) + "\n"


def frame_id(prompt: str) -> str:
    """Отпечаток контекста: версия формата уже внутри текста."""
    digest = hashlib.blake2b(prompt.encode(), digest_size=8)
    return f"{CONTEXT_FORMAT_VERSION}@{digest.hexdigest()}"


def assemble(
    *,
    tools: str,
    identity: str,
    history: Sequence[str] = (),
    effects: Sequence[str] = (),
    pins: Sequence[str] = (),
    task: str,
) -> Assembled:
    """Собрать промпт и его отпечаток."""
    prompt = canonical(
        tools=tools,
        identity=identity,
        history=history,
        effects=effects,
        pins=pins,
        task=task,
    )
    return Assembled(prompt=prompt, frame_id=frame_id(prompt))
