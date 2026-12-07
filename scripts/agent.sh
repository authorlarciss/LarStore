#!/usr/bin/env bash
# Ритуалы агента: короткий вывод вместо длинных логов.
#
#   scripts/agent.sh status            — ветка, версия, тег, последний CI
#   scripts/agent.sh verify [версия]   — PyPI: код ответа по версии и что в индексе
#   scripts/agent.sh gate              — make check, только итог и причины падений
#   scripts/agent.sh release X.Y.Z     — версия+коммит+тег+пуш (проза CHANGELOG — вручную)
#   scripts/agent.sh watch TAG         — ждать CI ограниченное время и сказать итог
#
# Скрипт ничего не решает за агента: он печатает ровно то, что нужно для
# следующего шага, и не заливает мегабайты логов в контекст.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-/tmp/ghcache}"
PY=".venv/bin/python"
PKG="$(sed -n 's/^name = "\(.*\)"/\1/p' pyproject.toml | head -1)"

version() { "$PY" -c "import larstore; print(larstore.__version__)"; }

cmd_status() {
  local v branch tag dirty ci
  v="$(version)"
  branch="$(git rev-parse --abbrev-ref HEAD)"
  tag="$(git describe --tags --abbrev=0 2>/dev/null || echo none)"
  dirty="$(git status --porcelain | wc -l | tr -d ' ')"
  # Последний *завершённый* запуск своей ветки: свежий может ещё идти.
  ci="$(gh run list --limit 10 --json headBranch,status,conclusion \
        -q "[.[] | select(.status == \"completed\" and .headBranch == \"$branch\")][0] | \"\\(.headBranch)=\\(.conclusion)\"" 2>/dev/null || echo unknown)"
  echo "version=$v branch=$branch tag=$tag dirty=$dirty ci=$ci"
}

cmd_verify() {
  local v="${1:-$(version)}" latest
  printf '%s %s: %s\n' "$PKG" "$v" \
    "$(curl -s -o /dev/null -w '%{http_code}' -m 15 "https://pypi.org/pypi/$PKG/$v/json")"
  # JSON-эндпоинт отстаёт от simple-индекса: показываем оба.
  latest="$(curl -s -m 10 "https://pypi.org/simple/$PKG/" \
            | "$PY" -c '
import re, sys
html = sys.stdin.read()
vers = sorted(set(re.findall(rf">{re.escape(sys.argv[1])}-(\d+\.\d+\.\d+)", html)),
              key=lambda v: tuple(int(x) for x in v.split(".")))
print(vers[-1] if vers else "?")
' "$PKG" 2>/dev/null)"
  printf 'simple-index latest: %s\n' "${latest:-?}"
}

cmd_gate() {
  local log rc summary
  log="$(mktemp)"
  make check >"$log" 2>&1
  rc=$?
  summary="$(grep -E "passed" "$log" | tail -1)"
  mkdir -p .dsh 2>/dev/null || true
  printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%MZ')" "$summary" > .dsh/last-gate.txt 2>/dev/null || true
  if [ $rc -eq 0 ]; then
    grep -E "passed|TOTAL" "$log" | tail -2
  else
    grep -E "error:|Error|FAILED|BROKEN" "$log" | head -10
    echo "gate: FAILED (полный лог: $log)"
  fi
  return $rc
}

cmd_release() {
  local v="${1:?нужна версия X.Y.Z}"
  CURRENT="$(version)" NEW="$v" "$PY" - <<'PY'
import os, pathlib
path = pathlib.Path("larstore/mu/public/__init__.py")
text = path.read_text(encoding="utf-8")
old = f'__version__ = "{os.environ["CURRENT"]}"'
new = f'__version__ = "{os.environ["NEW"]}"'
if old not in text:
    raise SystemExit(f"не найдено: {old}")
path.write_text(text.replace(old, new, 1), encoding="utf-8")
PY
  git add -A
  git commit -q -m "chore: релиз $v" || true
  git tag -a "v$v" -m "$v"
  git branch -f omega HEAD
  GIT_SSH_COMMAND='ssh -F /dev/null' git push -q origin HEAD omega "refs/tags/v$v" || {
    echo "release: push failed"; return 1; }
  echo "release: v$v запушен; дальше: scripts/agent.sh watch v$v"
}

cmd_watch() {
  local tag="${1:?нужен тег, например v0.8.0}"
  local timeout="${2:-360}" rid rc
  sleep 20
  rid="$(gh run list --limit 10 --json databaseId,headBranch \
        -q ".[] | select(.headBranch==\"$tag\") | .databaseId" | head -1)"
  if [ -z "$rid" ]; then echo "watch: запуск для $tag не найден"; return 1; fi
  timeout "$timeout" gh run watch "$rid" --exit-status --interval 20 >/tmp/watch.log 2>&1
  rc=$?
  if [ $rc -eq 0 ]; then
    echo "watch $tag: success"
  else
    gh run view "$rid" --json jobs -q '.jobs[] | "\(.name): \(.conclusion)"' 2>/dev/null \
      | grep -v success || true
  fi
  return $rc
}

case "${1:-}" in
  status) cmd_status ;;
  verify) shift; cmd_verify "$@" ;;
  gate) cmd_gate ;;
  release) shift; cmd_release "$@" ;;
  watch) shift; cmd_watch "$@" ;;
  *) sed -n '2,12p' "$0"; exit 2 ;;
esac
