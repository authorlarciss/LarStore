"""Чтение и запись `log.jsonl`: атомарный append, устойчивое чтение.

Запись одной строкой через `O_APPEND` + `fsync` (ADR-0011 п.6): либо строка
попала целиком, либо не попала вовсе. Читатель терпим к последней неполной
строке — так падение посреди записи не делает лог нечитаемым.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path

from larstore.psi.contracts.alpha import LogRecord


class LogCorruptedError(RuntimeError):
    """Строка лога не разбирается — данные испорчены, а не «пропускаем»."""


def append_record(path: Path, record: LogRecord) -> None:
    """Дописать запись в лог атомарно."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(
        record.model_dump(mode="json", by_alias=True), ensure_ascii=False, sort_keys=True
    )
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(descriptor, (line + "\n").encode())
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def iter_records(path: Path) -> Iterator[LogRecord]:
    """Прочитать записи по порядку; неполная последняя строка игнорируется."""
    if not path.exists():
        return
    raw = path.read_text(encoding="utf-8")
    lines = raw.split("\n")
    for index, line in enumerate(lines):
        if not line:
            continue
        is_last = index == len(lines) - 1 or not any(lines[index + 1 :])
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as error:
            if is_last:
                return
            raise LogCorruptedError(f"{path}:{index + 1}: {error}") from error
        yield LogRecord.model_validate(payload)


def read_records(path: Path) -> tuple[LogRecord, ...]:
    """Прочитать все записи лога."""
    return tuple(iter_records(path))
