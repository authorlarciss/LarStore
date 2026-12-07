#!/usr/bin/env python3
"""Чистка ссылок на примеры после `prune_examples`.

Удалить файлы мало: фасады `*/public/__init__.py`, `psi/contracts/*`,
`psi/bootstrap` и `main` продолжают ссылаться на снятые модули, и форк
получает красный `make check`. Здесь эти ссылки убираются механически;
архитектурные решения (что вместо примера) остаются человеку.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

#: Имена примеров, исчезающих вместе с файлами.
REMOVED_NAMES: Final[frozenset[str]] = frozenset(
    {
        "Application",
        "BetaResolver",
        "IApplication",
        "IEvent",
        "IEventBus",
        "IProcessor",
        "IWorkflow",
        "build_application",
    }
)

#: import-пути модулей-примеров.
REMOVED_MODULES: Final[frozenset[str]] = frozenset(
    {
        "larstore.alpha.public.events",
        "larstore.beta._internal.workflow",
        "larstore.beta.public.interfaces",
        "larstore.beta.public.resolver",
        "larstore.psi.application",
        "larstore.psi.interfaces",
    }
)

BOOTSTRAP_STUB: Final[str] = (
    '"""Сборка контекста проекта.\n\nПример `Application` удалён при форке: здесь своя сборка.\n"""\n\nfrom larstore.psi.context import Context\n\n\ndef build_context() -> Context:\n    """Создать контекст и зарегистрировать модули проекта."""\n    return Context()\n\n\n__all__ = ["build_context"]\n'
)

MAIN_STUB: Final[str] = (
    '"""Точка входа проекта."""\n\nfrom larstore.psi.bootstrap import build_context\n\n\ndef main() -> None:\n    """Запуск проекта: создаём контекст (дальше — своя логика)."""\n    build_context()\n\n\nif __name__ == "__main__":\n    main()\n'
)


def _rewrite(path: Path) -> bool:
    """Убрать импорты и `__all__` удалённых примеров. True — файл изменён."""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    kept: list[str] = []
    changed = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(("from ", "import ")):
            parts = stripped.split()
            module = parts[1].rstrip(".") if stripped.startswith("from ") else ""
            tail = stripped.split(" import ", 1)[-1]
            imported = {part.split(" as ")[0].strip() for part in tail.split(",")}
            if module in REMOVED_MODULES or (imported & REMOVED_NAMES):
                changed = True
                continue
        if stripped.startswith("__all__") and "[" in stripped:
            raw = stripped.split("[", 1)[1].rstrip("]")
            names = [part.strip().strip('"').strip("'") for part in raw.split(",") if part.strip()]
            remaining = [name for name in names if name not in REMOVED_NAMES]
            if len(remaining) != len(names):
                changed = True
                if not remaining:
                    kept.append("__all__: list[str] = []\n")
                else:
                    body = ", ".join(f'"{name}"' for name in remaining)
                    kept.append(f"__all__ = [{body}]\n")
                continue
        kept.append(line)
    if changed:
        path.write_text("".join(kept), encoding="utf-8")
    return changed


def _imports_examples(text: str) -> bool:
    """Ссылается ли модуль на снятые примеры — по AST, а не по подстроке.

    Подстрока ловит упоминания в комментариях и строках («в отличие от
    Application…») и удаляет живые тесты. Проверяем только импорты.
    """
    import ast

    try:
        tree = ast.parse(text)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module in REMOVED_MODULES:
                return True
            if any(alias.name in REMOVED_NAMES for alias in node.names):
                return True
            if node.module and any(
                node.module.startswith(f"{module}.") for module in REMOVED_MODULES
            ):
                return True
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in REMOVED_MODULES:
                    return True
                if any(alias.name.startswith(f"{module}.") for module in REMOVED_MODULES):
                    return True
    return False


def clean_tests(root: Path, *, dry_run: bool = False) -> list[str]:
    """Удалить тесты, которые проверяют только снятые примеры.

    Решение принимается по импортам (AST): тест, который лишь упоминает
    `Application` в комментарии, остаётся. Удаляется файл, который
    действительно импортирует снятый модуль или имя.
    """
    removed: list[str] = []
    tests = root / "tau"
    if not tests.is_dir():
        return removed
    for path in sorted(tests.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if not text or not _imports_examples(text):
            continue
        if not dry_run:
            path.unlink()
        removed.append(str(path.relative_to(root)))
    return removed


def clean_reexports(root: Path, *, dry_run: bool = False) -> list[str]:
    """Почистить фасады и сборку. Вернуть список изменённых файлов."""
    changed: list[str] = []
    for path in sorted((root / "larstore").rglob("*.py")):
        if not path.is_file():
            continue
        if dry_run:
            original = path.read_text(encoding="utf-8")
            _rewrite(path)
            touched = path.read_text(encoding="utf-8") != original
            path.write_text(original, encoding="utf-8")
            if touched:
                changed.append(str(path.relative_to(root)))
        elif _rewrite(path):
            changed.append(str(path.relative_to(root)))
    bootstrap = root / "larstore" / "psi" / "bootstrap" / "__init__.py"
    if bootstrap.is_file() and "build_application" in bootstrap.read_text(encoding="utf-8"):
        if not dry_run:
            bootstrap.write_text(BOOTSTRAP_STUB, encoding="utf-8")
        changed.append(str(bootstrap.relative_to(root)))
    entry = root / "larstore" / "main.py"
    if entry.is_file() and "build_application" in entry.read_text(encoding="utf-8"):
        if not dry_run:
            entry.write_text(MAIN_STUB, encoding="utf-8")
        changed.append(str(entry.relative_to(root)))
    return changed
