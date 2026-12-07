"""Механика `lease.json`: атомарный захват, замена, чтение.

Политика (TTL, перехват, события в лог) — выше, в хранилище; здесь только
надёжная запись файла, чтобы два процесса не создали захват одновременно.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def read_lease(path: Path) -> dict[str, Any] | None:
    """Прочитать захват целиком или `None`, если его нет."""
    if not path.exists():
        return None
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def create_exclusive(path: Path, data: dict[str, Any]) -> bool:
    """Создать захват атомарно. `False` — файл уже существует."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    try:
        os.write(descriptor, json.dumps(data, ensure_ascii=False, sort_keys=True).encode())
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return True


def replace_lease(path: Path, data: dict[str, Any]) -> None:
    """Заменить захват атомарно (перехват или heartbeat)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    os.replace(temporary, path)


def remove_lease(path: Path) -> None:
    """Снять захват, если он есть."""
    path.unlink(missing_ok=True)
