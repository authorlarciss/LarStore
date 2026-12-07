"""Проверка инвариантов лога (ADR-0013, таблица в п.5).

Функция чистая: получает манифест и записи, возвращает список нарушений.
Никакого ввода-вывода — поэтому её можно вызывать и в тестах, и в CLI, и
после любого изменения формата.

Проверки, требующие индекса (совпадение с логом), живут в обёртке хранилища:
этот модуль про содержимое, а не про файлы.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from larstore.beta.public.payloads import dyn_from, effect_from, pin_from, turn_from
from larstore.psi.contracts.alpha import (
    DynTurn,
    Kind,
    LogRecord,
    Pin,
    Problem,
    ProblemKind,
    Session,
    Turn,
)

#: Виды записей, содержащих турн.
TURN_KINDS = frozenset({Kind.TURN_USER, Kind.TURN_AGENT})


def _problem(kind: ProblemKind, detail: str) -> Problem:
    return Problem(kind=kind, detail=detail)


def verify(
    session: Session,
    records: Sequence[LogRecord],
    *,
    context: str | None = None,
) -> tuple[Problem, ...]:
    """Проверить записи сессии; `context` — собранный промпт для сверки пинов."""
    problems: list[Problem] = []
    problems.extend(_check_sequence(records))

    turns: dict[str, Turn] = {}
    dyns: list[DynTurn] = []
    pins: list[Pin] = []

    for record in records:
        if record.kind in TURN_KINDS:
            try:
                turn = turn_from(record, session.id)
            except (ValueError, KeyError, TypeError) as error:
                problems.append(_problem(ProblemKind.BAD_PAYLOAD, f"turn {record.seq}: {error}"))
                continue
            turns[str(turn.id)] = turn
        elif record.kind is Kind.DYN:
            try:
                dyns.append(dyn_from(record, session.id))
            except (ValueError, KeyError, TypeError, IndexError) as error:
                problems.append(_problem(ProblemKind.BAD_PAYLOAD, f"dyn {record.seq}: {error}"))
        elif record.kind is Kind.PIN:
            try:
                pins.append(pin_from(record, session.id))
            except (ValueError, KeyError, TypeError) as error:
                problems.append(_problem(ProblemKind.BAD_PAYLOAD, f"pin {record.seq}: {error}"))
        elif record.kind is Kind.EFFECT:
            try:
                effect = effect_from(record, session.id)
            except (ValueError, KeyError, TypeError) as error:
                problems.append(_problem(ProblemKind.BAD_PAYLOAD, f"effect {record.seq}: {error}"))
                continue
            if effect.kind.value == "write" and effect.undo_ref is None and not effect.irreversible:
                problems.append(
                    _problem(ProblemKind.EFFECT_WITHOUT_UNDO, f"{effect.id}: {effect.path}")
                )

    problems.extend(_check_dyn(dyns, turns))
    problems.extend(_check_pins(pins, context))
    return tuple(problems)


def _check_sequence(records: Sequence[LogRecord]) -> list[Problem]:
    """`seq` идёт 1..N без пропусков и дублей."""
    seen = [record.seq for record in records]
    if sorted(seen) == list(range(1, len(seen) + 1)):
        return []
    duplicates = sorted(value for value, count in Counter(seen).items() if count > 1)
    return [
        _problem(
            ProblemKind.SEQ_GAP,
            f"ожидалось 1..{len(seen)}; дубли: {duplicates or 'нет'}",
        )
    ]


def _check_dyn(dyns: Sequence[DynTurn], turns: dict[str, Turn]) -> list[Problem]:
    """Цепочки `supersedes`, привязка к статике, пересечение активных диапазонов."""
    problems: list[Problem] = []
    known = {str(dyn.id) for dyn in dyns}
    superseded = {str(dyn.supersedes) for dyn in dyns if dyn.supersedes is not None}

    for target in sorted(superseded - known):
        problems.append(_problem(ProblemKind.DANGLING_SUPERSEDE, f"dyn supersedes {target}"))

    for dyn in dyns:
        if str(dyn.static_turn_id) not in turns:
            problems.append(
                _problem(ProblemKind.DYN_WITHOUT_TURN, f"{dyn.id} → {dyn.static_turn_id}")
            )

    active = [dyn for dyn in dyns if str(dyn.id) not in superseded]
    for index, first in enumerate(active):
        for second in active[index + 1 :]:
            if first.covers_from <= second.covers_to and second.covers_from <= first.covers_to:
                problems.append(_problem(ProblemKind.COVERS_OVERLAP, f"{first.id} и {second.id}"))
    return problems


def _check_pins(pins: Sequence[Pin], context: str | None) -> list[Problem]:
    """Висячие отмены и присутствие активных пинов в собранном контексте."""
    problems: list[Problem] = []
    known = {str(pin.id) for pin in pins}
    superseded = {str(pin.supersedes) for pin in pins if pin.supersedes is not None}

    for target in sorted(superseded - known):
        problems.append(_problem(ProblemKind.DANGLING_SUPERSEDE, f"pin supersedes {target}"))

    if context is None:
        return problems
    for pin in pins:
        if str(pin.id) in superseded:
            continue
        text = pin.text.strip()
        if text and text not in context:
            problems.append(_problem(ProblemKind.PIN_NOT_IN_CONTEXT, text[:120]))
    return problems
