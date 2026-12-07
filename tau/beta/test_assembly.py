"""Сборка контекста: детерминизм, порядок блоков, версия формата."""

from __future__ import annotations

from larstore.alpha.public.context import Assembled
from larstore.beta.public import assemble, canonical, frame_id


def build() -> Assembled:
    return assemble(
        tools="bash, edit",
        identity="LAR",
        history=["turn 1"],
        effects=["write src/a.py"],
        pins=["без таблиц"],
        task="сделай",
    )


def test_assembly_is_byte_identical_for_same_input() -> None:
    first = build()
    second = build()
    assert first.prompt == second.prompt
    assert first.frame_id == second.frame_id


def test_frame_id_carries_format_version() -> None:
    result = assemble(tools="t", identity="i", task="x")
    assert result.frame_id.startswith("ctx-1@")
    assert result.frame_id == frame_id(result.prompt)


def test_blocks_follow_fixed_order() -> None:
    prompt = canonical(
        tools="TOOLS",
        identity="IDENTITY",
        history=["H1"],
        effects=["E1"],
        pins=["P1"],
        task="TASK",
    )
    order = [
        prompt.index(marker)
        for marker in ("## tools", "## identity", "## history", "## effects", "## pins", "## task")
    ]
    assert order == sorted(order)
    assert prompt.startswith("# ctx-1\n")


def test_changing_pins_changes_frame_id() -> None:
    base = assemble(tools="t", identity="i", pins=["a"], task="x")
    changed = assemble(tools="t", identity="i", pins=["a", "b"], task="x")
    assert base.frame_id != changed.frame_id


def test_empty_sections_are_stable() -> None:
    prompt = canonical(tools="t", identity="i", history=[], effects=[], pins=[], task="x")
    assert "## history\n\n## effects" in prompt
