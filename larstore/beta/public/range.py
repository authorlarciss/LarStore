"""Выжимка диапазона: эфемерный прогон без записи в историю (ADR-0017).

Агент получает тот же собранный контекст (тот же префикс → попадание в кеш)
плюс инструкцию «сожми сообщения такие-то». В статику и динамику ничего не
пишется: наружу уходит только артефакт в склад выжимок.

Раннер инжектируется: библиотека не знает ни про мост, ни про модель, поэтому
тестируется фейком.
"""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime
from uuid import uuid4

from larstore.beta.public.build import build_context
from larstore.beta.public.line import line_from, position
from larstore.psi.contracts.alpha import (
    SessionId,
    Snapshot,
    Summary,
    SummaryId,
    TurnId,
)
from larstore.psi.contracts.delta import IStore, ISummaries, LeaseMismatchError

#: Прогон: получает готовый промпт, возвращает текст выжимки.
Runner = Callable[[str], Awaitable[str]]


def line_hash(turns: Sequence[TurnId]) -> str:
    """Отпечаток выбранных турнов: снимок не зависит от позиций в линии."""
    digest = hashlib.blake2b("\n".join(str(turn) for turn in turns).encode(), digest_size=8)
    return digest.hexdigest()


def _instruction(positions: Sequence[str], ratio: float | None, symbols: int) -> str:
    where = ", ".join(positions) if positions else "выбранные сообщения"
    if ratio is not None:
        share = f"примерно {int(ratio * 100)}% от исходного объёма"
    else:
        share = f"не более {symbols} символов"
    return (
        f"Сожми выделенные сообщения ({where}) {share}. "
        "Верни только текст выжимки, без пояснений и без вступлений."
    )


async def make_range_summary(
    store: IStore,
    summaries: ISummaries,
    session_id: SessionId,
    *,
    turns: Sequence[TurnId],
    runner: Runner | None,
    client_id: str,
    now: datetime,
    ratio: float | None = None,
    tip: TurnId | None = None,
    tools: str = "",
    identity: str = "",
) -> tuple[Summary | None, str]:
    """Собрать промпт и (если дан раннер) сохранить выжимку.

    Возвращает пару `(summary, prompt)`; без раннера `summary is None` — это
    режим «показать, что было бы отправлено».
    """
    if not turns:
        raise ValueError("не выбрано ни одного сообщения")
    lease = store.lease(session_id)
    if lease is None or str(lease.client_id) != client_id:
        raise LeaseMismatchError("выжимку делает только держатель lease")

    records = await store.read(session_id)
    full_line = line_from(records, session_id, tip=tip)
    by_id = {turn.id: index for index, turn in enumerate(full_line, 1)}
    missing = [str(turn) for turn in turns if turn not in by_id]
    if missing:
        raise KeyError(f"turn not in line: {', '.join(missing)}")

    positions = [position(full_line[by_id[turn] - 1], by_id[turn]) for turn in turns]
    symbols = sum(len(full_line[by_id[turn] - 1].text) for turn in turns)
    assembled = await build_context(
        store,
        session_id,
        task=_instruction(positions, ratio, symbols),
        tools=tools,
        identity=identity,
        window=0,
        tip=tip,
    )
    if runner is None:
        return None, assembled.prompt

    text = (await runner(assembled.prompt)).strip()
    if not text:
        raise ValueError("раннер вернул пустую выжимку")

    session = await store.session(session_id)
    summary = Summary(
        id=SummaryId(f"sm_{uuid4().hex[:10]}"),
        text=text,
        turns=tuple(turns),
        snapshot=Snapshot(
            tip=full_line[-1].id if full_line else None,
            line_hash=line_hash(turns),
            context_mode=session.context_mode,
            frame_id=assembled.frame_id,
        ),
        source_session=session_id,
        ratio=ratio,
        created_at=now,
    )
    await summaries.save(summary)
    return summary, assembled.prompt
