#!/usr/bin/env bash
# Генератор STATE.md: факты о репозитории, которые агент иначе собирает руками.
#
#   scripts/state.sh          — переписать STATE.md
#   scripts/state.sh --check  — проверить, что файл не устарел (exit 1)
#
# Источники: файлы версий, git, PyPI, отметка последнего гейта. Ничего не
# додумывает: если данных нет, печатает «?».
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PY=".venv/bin/python"
OUT="STATE.md"
PKG="$(sed -n 's/^name = "\(.*\)"/\1/p' pyproject.toml | head -1)"

product_version() { "$PY" -c "import larstore; print(larstore.__version__)" 2>/dev/null || echo "?"; }
contract_version() {
  "$PY" -c "from larstore.mu.public import CONTRACT_VERSION; print(CONTRACT_VERSION)" 2>/dev/null || echo "?"
}
# JSON-эндпоинт PyPI отдаёт latest из кэша и отстаёт после релиза:
# версию берём из simple-индекса, по нему и ставит pip.
pypi_latest() {
  "$PY" -c '
import re, sys, urllib.request
pkg = sys.argv[1]
html = urllib.request.urlopen(f"https://pypi.org/simple/{pkg}/", timeout=15).read().decode()
vers = {m.group(1) for m in re.finditer(rf">{re.escape(pkg)}-(\d+\.\d+\.\d+)", html)}
print(max(vers, key=lambda v: tuple(int(x) for x in v.split("."))) if vers else "?")
' "$PKG" 2>/dev/null || echo "?"
}

build() {
  local pv cv branch tag dirty ci last_gate
  pv="$(product_version)"; cv="$(contract_version)"
  branch="$(git rev-parse --abbrev-ref HEAD)"
  tag="$(git describe --tags --abbrev=0 2>/dev/null || echo none)"
  # Сам STATE.md не считаем: иначе поле «незакоммиченных» не сходится никогда.
  dirty="$(git status --porcelain -- . ':(exclude)STATE.md' | wc -l | tr -d ' ')"
  ci="$(XDG_CACHE_HOME=/tmp/ghcache gh run list --limit 10 --json headBranch,status,conclusion \
        -q "[.[] | select(.status == \"completed\" and .headBranch == \"$branch\")][0] | \"\\(.headBranch)=\\(.conclusion)\"" 2>/dev/null || echo unknown)"
  last_gate="$(cat .dsh/last-gate.txt 2>/dev/null || echo "не запускался")"

  cat <<EOF
# STATE — состояние репозитория (генерируется)

Файл создан \`scripts/state.sh\` $(date -u '+%Y-%m-%dT%H:%MZ'). Руками не
править: \`make state\` перезапишет. Нужен, чтобы агент не собирал эти факты
отдельными командами.

## Версии

| Что | Версия |
|---|---|
| пакет (\`$PKG\`) | $pv |
| контракт | $cv |

## Репозиторий

| Что | Значение |
|---|---|
| ветка | $branch |
| последний тег | $tag |
| незакоммиченных файлов | $dirty |
| последний CI | $ci |
| последний гейт | $last_gate |

## Индекс (PyPI, на момент генерации)

| Пакет | Версия |
|---|---|
| $PKG | $(pypi_latest) |

## Куда смотреть

- правила работы и ритуалы — \`AGENTS.md\`
- очередь шагов и релизная политика — \`lambda/DELIVERY.md\`
- фазы и критерии — \`lambda/PLAN.md\`
- решения — \`lambda/adr/\`
- новейшая история решений — \`CHANGELOG.md\`
- архитектура и границы модулей — \`lambda/ARCHITECTURE.md\`
EOF
}

if [ "${1:-}" = "--check" ]; then
  tmp="$(mktemp)"; build >"$tmp"
  if diff -q "$tmp" "$OUT" >/dev/null 2>&1; then echo "state: актуален"; rm -f "$tmp"; exit 0; fi
  echo "state: устарел (make state)"; rm -f "$tmp"; exit 1
fi

build >"$OUT"
echo "state: записан $OUT"
