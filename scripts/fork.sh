#!/usr/bin/env bash
# Форк шаблона одним заходом: фиксированный порядок шагов и отчёт.
#
#   scripts/fork.sh --to mypkg             — снять template-обвязку, примеры,
#                                            переименовать пакет
#   scripts/fork.sh --to mypkg --dry-run   — показать, что будет сделано
#   scripts/fork.sh --to mypkg --skip-examples
#   scripts/fork.sh --to mypkg --check     — в конце прогнать make check
#   scripts/fork.sh --to mypkg --force     — разрешить грязное дерево
#
# Порядок шагов не случаен:
#   1) strip_template — сносит tau/template и маркер `template:`; после него
#      тесты шаблона не мешают;
#   2) prune_examples — удаляет примеры паттернов вместе с их тестами; до
#      переименования файлов меньше, и править импорты дешевле;
#   3) rename_package — последним: он переписывает импорты во всех оставшихся
#      файлах, поэтому всё лишнее должно быть уже удалено.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${PY:-.venv/bin/python}"
[ -x "$PY" ] || PY="python3"

TARGET=""
DRY=""
SKIP_EXAMPLES=""
RUN_CHECK=""
FORCE=""

usage() {
  sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
  case "$1" in
    --to) TARGET="${2:?нужно имя пакета}"; shift 2 ;;
    --dry-run) DRY="--dry-run"; shift ;;
    --skip-examples) SKIP_EXAMPLES="1"; shift ;;
    --check) RUN_CHECK="1"; shift ;;
    --force) FORCE="1"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "fork: неизвестный аргумент $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [ -z "$TARGET" ]; then
  echo "fork: нужен --to <имя пакета>, например --to mypkg" >&2
  exit 2
fi

if [ -z "$DRY" ] && [ -z "$FORCE" ]; then
  if [ -n "$(git status --porcelain 2>/dev/null)" ]; then
    echo "fork: дерево грязное — закоммитьте или запустите с --force" >&2
    exit 2
  fi
fi

step() { printf '\n== %s\n' "$1"; }

step "1/5 strip-template"
"$PY" -m eta.strip_template --root "$ROOT" $DRY

if [ -n "$SKIP_EXAMPLES" ]; then
  step "2/5 prune-examples — пропущен (--skip-examples)"
else
  step "2/5 prune-examples"
  "$PY" -m eta.prune_examples --root "$ROOT" $DRY
fi

step "3/5 rename-package -> $TARGET"
"$PY" -m eta.rename_package --root "$ROOT" --to "$TARGET" $DRY

if [ -z "$DRY" ]; then
  # Инструмент одноразовый: он уже переименовал пакет и переписал тексты,
  # включая собственные константы и тестовые фикстуры. В форке он больше не
  # нужен, а его тесты после переименования проверяли бы себя.
  rm -f "$ROOT/eta/rename_package.py" "$ROOT/tau/eta/test_rename_package.py"
  echo "removed: eta/rename_package.py, tau/eta/test_rename_package.py (одноразовые)"
fi

if [ -z "$DRY" ]; then
  # rename переписывает импорты построчно: длинные строки и порядок импортов
  # после него не совпадают с ruff. Форматируем и чиним здесь, а не руками.
  step "4/5 форма: ruff format + ruff check --fix"
  "$PY" -m ruff format . >/dev/null
  "$PY" -m ruff check --fix . >/dev/null || true

  # Белые списки import-linter и фасады выводятся из дерева: после смены
  # имени пакета их надо пересчитать, иначе contracts-check красный.
  step "5/5 контракты: sync_contracts"
  "$PY" -m eta.sync_contracts >/dev/null
fi

if [ -z "$DRY" ]; then
  # Смоук форка: после чистки остаются пустые фасады и заготовка
  # build_context — без теста они не покрыты, и порог 93% не держится.
  step "смоук: tau/psi/test_smoke.py"
  mkdir -p "$ROOT/tau/psi"
  cat > "$ROOT/tau/psi/test_smoke.py" <<SMOKE
"""Смоук форка: пакет и его фасады импортируются, контекст создаётся."""

from __future__ import annotations

import importlib

from ${TARGET}.psi import Context
from ${TARGET}.psi.bootstrap import build_context

AXES = ("alpha", "beta", "gamma", "delta", "epsilon", "iota", "psi", "sigma", "mu", "zeta")


def test_facades_import() -> None:
    """Каждый модуль пакета импортируется: фасады не ссылаются на снятое."""
    for axis in AXES:
        importlib.import_module(f"${TARGET}.{axis}")


def test_context_registry() -> None:
    """Контекст регистрирует и отдаёт экземпляры, на отсутствии — KeyError."""
    context = build_context()
    assert isinstance(context, Context)
    context.register("resolver", object())
    assert context.resolve("resolver") is not None
    try:
        context.resolve("missing")
    except KeyError:
        pass
    else:  # pragma: no cover - защита от регрессии
        raise AssertionError("resolve должен бросать KeyError")


def test_logging_filter() -> None:
    """Контекстный фильтр логов добавляет request_id/user_id."""
    import logging

    from ${TARGET}.sigma._internal.filters import ContextFilter
    from ${TARGET}.sigma.public.context import request_id_var, user_id_var

    token_req = request_id_var.set("req-1")
    token_user = user_id_var.set("user-1")  # type: ignore[arg-type]
    try:
        record = logging.LogRecord("x", logging.INFO, __file__, 1, "m", None, None)
        assert ContextFilter().filter(record) is True
        assert record.request_id == "req-1"  # type: ignore[attr-defined]
        assert record.user_id == "user-1"  # type: ignore[attr-defined]
    finally:
        request_id_var.reset(token_req)
        user_id_var.reset(token_user)
SMOKE
  "$PY" -m ruff format "$ROOT/tau/psi/test_smoke.py" >/dev/null 2>&1 || true
fi

if [ -n "$RUN_CHECK" ] && [ -z "$DRY" ]; then
  step "проверка: make check"
  if make check; then
    echo "fork: make check — зелёный"
  else
    echo "fork: make check — красный, это ожидаемо на первом прогоне:" >&2
    echo "  prune_examples убирает примеры, но реэкспорты в фасадах," >&2
    echo "  psi/bootstrap, psi/__init__ и main правятся руками." >&2
    echo "  Поправьте по чек-листу выше и повторите make check." >&2
    exit 1
  fi
fi

cat <<'NEXT'

fork: готово. Дальше руками:
  - pyproject.toml: description, [project.urls], при необходимости license;
  - README.md: название и назначение (ссылки на BaseLar оставить как форк);
  - CHANGELOG.md: с чистого листа, с `## [0.1.0]`;
  - lambda/PLAN.md и lambda/DELIVERY.md: под свой продукт;
  - larstore/mu/public/__init__.py: версия и CONTRACT_VERSION;
  - make gate и scripts/agent.sh status.
NEXT
