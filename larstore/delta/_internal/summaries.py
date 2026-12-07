"""Склад выжимок диапазона: файлы вне сессий (ADR-0017).

Истина — `$LAR_HOME/summaries/<id>.toml`. Склад не знает про сессии: связь
только через `source_session` и перечень `turn_id`, поэтому выжимка
переживает удаление исходной сессии.
"""

from __future__ import annotations

import json
import tomllib
from datetime import datetime
from pathlib import Path

from larstore.psi.contracts.alpha import (
    ContextMode,
    SessionId,
    Snapshot,
    Summary,
    SummaryId,
    TurnId,
)

SUMMARIES_DIRNAME = "summaries"
SUMMARY_SUFFIX = ".toml"


class UnknownSummaryError(RuntimeError):
    """Выжимки нет в складе."""


def _toml(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)


def _write_summary(path: Path, summary: Summary) -> None:
    snapshot = summary.snapshot
    lines = [
        f"id = {_toml(str(summary.id))}",
        f"text = {_toml(summary.text)}",
        f"turns = [{', '.join(_toml(str(turn)) for turn in summary.turns)}]",
        f"source_session = {_toml(str(summary.source_session))}",
        f"created_at = {_toml(summary.created_at.isoformat())}",
        f"orphaned = {_toml(summary.orphaned)}",
    ]
    if summary.ratio is not None:
        lines.append(f"ratio = {_toml(summary.ratio)}")
    lines.extend(
        [
            "[snapshot]",
            f"line_hash = {_toml(snapshot.line_hash)}",
            f"context_mode = {_toml(str(snapshot.context_mode))}",
        ]
    )
    if snapshot.tip is not None:
        lines.append(f"tip = {_toml(str(snapshot.tip))}")
    if snapshot.frame_id is not None:
        lines.append(f"frame_id = {_toml(snapshot.frame_id)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _read_summary(path: Path) -> Summary:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    snapshot = data.get("snapshot", {})
    return Summary(
        id=SummaryId(data["id"]),
        text=data["text"],
        turns=tuple(TurnId(turn) for turn in data["turns"]),
        snapshot=Snapshot(
            tip=TurnId(snapshot["tip"]) if snapshot.get("tip") else None,
            line_hash=snapshot["line_hash"],
            context_mode=ContextMode(snapshot["context_mode"]),
            frame_id=snapshot.get("frame_id"),
        ),
        source_session=SessionId(data["source_session"]),
        ratio=data.get("ratio"),
        orphaned=bool(data.get("orphaned", False)),
        created_at=datetime_from(data["created_at"]),
    )


def datetime_from(raw: str) -> datetime:
    """Разбор RFC3339 без внешних зависимостей."""
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


class FileSummaries:
    """Склад выжимок на файлах."""

    def __init__(self, root: Path) -> None:
        self._dir = root / SUMMARIES_DIRNAME

    async def save(self, summary: Summary) -> None:
        _write_summary(self._dir / f"{summary.id}{SUMMARY_SUFFIX}", summary)

    async def get(self, summary_id: SummaryId) -> Summary:
        path = self._dir / f"{summary_id}{SUMMARY_SUFFIX}"
        if not path.exists():
            raise UnknownSummaryError(str(summary_id))
        return _read_summary(path)

    async def list(self) -> tuple[Summary, ...]:
        if not self._dir.exists():
            return ()
        found = [_read_summary(path) for path in sorted(self._dir.glob(f"*{SUMMARY_SUFFIX}"))]
        found.sort(key=lambda item: item.created_at)
        return tuple(found)
