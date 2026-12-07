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

from larstore.psi.contracts.alpha import (
    ContextMode,
    DynTurn,
    Kind,
    LogRecord,
    Pin,
    Problem,
    ProblemKind,
    Session,
    Turn,
)
from larstore.psi.contracts.delta import dyn_from, effect_from, pin_from, turn_from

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
    problems.extend(_check_coverage(session, dyns, turns))
    problems.extend(_check_alternation(turns))
    problems.extend(_check_attachments(records, turns))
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


def _check_coverage(
    session: Session, dyns: Sequence[DynTurn], turns: dict[str, Turn]
) -> list[Problem]:
    """1:1 в dynamic; полное отсутствие выжимок в static (ADR-0016)."""
    if session.context_mode is ContextMode.STATIC:
        if dyns:
            return [
                _problem(
                    ProblemKind.DYN_IN_STATIC,
                    f"в static-сессии {len(dyns)} выжимок",
                )
            ]
        return []

    superseded = {str(dyn.supersedes) for dyn in dyns if dyn.supersedes is not None}
    active = [dyn for dyn in dyns if str(dyn.id) not in superseded]
    covered: dict[str, int] = {}
    for dyn in active:
        covered[str(dyn.static_turn_id)] = covered.get(str(dyn.static_turn_id), 0) + 1

    problems: list[Problem] = []
    for turn_id in sorted(turns):
        count = covered.get(turn_id, 0)
        if count == 0:
            problems.append(_problem(ProblemKind.DYN_MISSING, turn_id))
        elif count > 1:
            problems.append(_problem(ProblemKind.DYN_DUPLICATE, f"{turn_id}: {count}"))
    return problems


def _check_alternation(turns: dict[str, Turn]) -> list[Problem]:
    """Реплики чередуются: ответ идёт за промптом и наоборот (ADR-0017)."""
    problems: list[Problem] = []
    for turn in turns.values():
        parent = turns.get(str(turn.parent_id)) if turn.parent_id is not None else None
        if parent is not None and parent.author is turn.author:
            problems.append(
                _problem(
                    ProblemKind.TURN_ALTERNATION,
                    f"{turn.id} ({turn.author}) после {parent.id} ({parent.author})",
                )
            )
    return problems


def _check_attachments(records: Sequence[LogRecord], turns: dict[str, Turn]) -> list[Problem]:
    """Привязка ссылается на существующий турн и на непустую выжимку."""
    problems: list[Problem] = []
    for record in records:
        if record.kind is not Kind.ATTACHMENT:
            continue
        payload = record.payload
        summary_id = str(payload.get("summary_id") or "")
        before = str(payload.get("before_turn") or "")
        if not summary_id:
            problems.append(
                _problem(ProblemKind.BAD_PAYLOAD, f"attachment {record.seq}: нет summary_id")
            )
        if before not in turns:
            problems.append(
                _problem(
                    ProblemKind.BAD_PAYLOAD, f"attachment {record.seq}: {before} не существует"
                )
            )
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
