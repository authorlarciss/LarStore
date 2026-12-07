#!/usr/bin/env python3
"""Удаление примеров инфраструктурных паттернов BaseLar при форке.

`eta/strip_template.py` снимает *обвязку шаблона* (тесты раскладки, маркер).
Этот скрипт — следующий шаг: убирает **примеры**, которые в проекте должны
быть заменены своим кодом:

* `IEvent` (`alpha/public/events.py`);
* pipeline/event bus (`beta/_internal/workflow.py`, `beta/public/interfaces.py`,
  `beta/public/resolver.py`);
* `Application`/`IApplication` (`psi/application.py`, `psi/interfaces.py`);
* их тесты.

Скрипт делает только механическую часть и печатает чек-лист того, что надо
поправить руками: `psi/bootstrap`, `psi/__init__`, `main`, реэкспорты в
`psi/contracts/*`. После правок — `make contracts && make check`.

Использование::

    python -m eta.prune_examples --dry-run
    python -m eta.prune_examples
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Final

from eta.fork_cleanup import clean_reexports as _clean_reexports
from eta.fork_cleanup import clean_tests as _clean_tests

#: Файлы-примеры и их тесты (относительно корня проекта).
EXAMPLE_FILES: Final[tuple[str, ...]] = (
    "larstore/alpha/public/events.py",
    "larstore/beta/_internal/workflow.py",
    "larstore/beta/public/interfaces.py",
    "larstore/beta/public/resolver.py",
    "larstore/psi/application.py",
    "larstore/psi/interfaces.py",
    "tau/alpha/test_events.py",
    "tau/beta/test_processor.py",
    "tau/psi/test_application.py",
    "tau/psi/test_workflow_via_resolver.py",
)

CHECKLIST: Final[tuple[str, ...]] = (
    "README.md — убрать упоминания примеров",
    "pyproject.toml — описание, ссылки, лицензия форка",
)


def prune(root: Path, *, dry_run: bool = False) -> tuple[list[str], list[str]]:
    """Удалить примеры; вернуть `(удалённые, отсутствовавшие)`."""
    removed: list[str] = []
    missing: list[str] = []
    for relative in EXAMPLE_FILES:
        path = root / relative
        if not path.is_file():
            missing.append(relative)
            continue
        if dry_run:
            removed.append(relative)
            continue
        path.unlink()
        removed.append(relative)
    if removed and not dry_run:
        _clean_reexports(root)
        _clean_tests(root)
    return removed, missing


def print_report(removed: list[str], missing: list[str], *, dry_run: bool) -> None:
    """Напечатать результат и чек-лист."""
    verb = "would remove" if dry_run else "removed"
    for relative in removed:
        print(f"{verb}: {relative}")
    if not removed and not missing:
        print("nothing to prune")
    if missing:
        print(f"already absent: {len(missing)}")
    if removed or missing:
        print("\nnext (руками, архитектурные решения):")
        for item in CHECKLIST:
            print(f"  - {item}")
        print("  - затем: make contracts && make check")


def main(argv: list[str] | None = None) -> int:
    """Точка входа."""
    parser = argparse.ArgumentParser(description="Remove BaseLar example scaffolding")
    parser.add_argument("--dry-run", action="store_true", help="show what would be removed")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="project root (default: repository root)",
    )
    args = parser.parse_args(argv)

    removed, missing = prune(args.root, dry_run=args.dry_run)
    print_report(removed, missing, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
