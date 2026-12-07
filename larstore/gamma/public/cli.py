"""CLI `lar`: тонкая оболочка над портом хранилища.

Никакой бизнес-логики: команды только собирают аргументы, зовут `IStore` и
печатают результат. Так CLI и библиотека не расходятся.

Корень хранилища: `--root`, иначе `$LAR_HOME`, иначе `~/.local/share/lar`.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from larstore.psi.contracts import mu as mu_contract
from larstore.psi.contracts.alpha import (
    ClientId,
    ContextMode,
    Kind,
    PinId,
    Problem,
    Session,
    SessionId,
    SummaryId,
    TurnAuthor,
    TurnId,
)
from larstore.psi.contracts.beta import (
    DEFAULT_WINDOW,
    add_pin,
    add_turn,
    attach_summary,
    build_context,
    make_range_summary,
    position,
    verify_session,
    write_summary,
)
from larstore.psi.contracts.beta import acquire as beta_acquire
from larstore.psi.contracts.beta import line_from as build_line
from larstore.psi.contracts.beta import release as beta_release
from larstore.psi.contracts.delta import (
    LeaseMismatchError,
    SessionBusyError,
    SessionExistsError,
    StoreNotInitializedError,
    UnknownSessionError,
    open_index,
    open_store,
    open_summaries,
)

DEFAULT_HOME = Path.home() / ".local" / "share" / "lar"
EXIT_OK = 0
EXIT_PROBLEMS = 1
EXIT_ERROR = 2


def store_root(explicit: str | None) -> Path:
    """Корень хранилища по приоритету: флаг → окружение → домашний путь."""
    if explicit:
        return Path(explicit).expanduser()
    from_env = os.environ.get("LAR_HOME")
    return Path(from_env).expanduser() if from_env else DEFAULT_HOME


def new_id(prefix: str) -> str:
    """Короткий идентификатор записи."""
    return f"{prefix}_{uuid4().hex[:10]}"


def _now() -> datetime:
    return datetime.now(UTC)


async def _cmd_init(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    config = await store.setup(now=_now())
    print(f"хранилище: {store_root(args.root)}")
    print(f"id: {config.id}  schema: {config.schema_version}")
    return EXIT_OK


async def _cmd_session_new(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    session = Session(
        id=SessionId(args.id or new_id("s")),
        role=args.role,
        cwd=str(Path(args.cwd).expanduser().resolve()),
        project=args.project,
        context_mode=ContextMode(args.mode),
        created_at=_now(),
    )
    await store.create_session(session)
    print(f"сессия: {session.id}  роль: {session.role}  режим: {session.context_mode}")
    return EXIT_OK


async def _cmd_session_list(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    sessions = await store.sessions()
    if not sessions:
        print("сессий нет")
        return EXIT_OK
    for item in sessions:
        print(f"{item.id}  {item.context_mode}  {item.role}  {item.cwd}")
    return EXIT_OK


async def _cmd_session_show(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    session = await store.session(SessionId(args.session))
    lease = store.lease(SessionId(args.session))
    records = await store.read(SessionId(args.session))
    print(f"{session.id}  {session.context_mode}  {session.role}")
    print(f"каталог: {session.cwd}")
    print(f"записей: {len(records)}  last seq: {records[-1].seq if records else 0}")
    print(f"lease: {lease.client_id if lease else 'нет'}")
    return EXIT_OK


async def _cmd_acquire(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    lease = await beta_acquire(
        store,
        SessionId(args.session),
        client_id=ClientId(args.client_id),
        host=os.uname().nodename,
        pid=os.getpid(),
        now=_now(),
        ttl_seconds=args.ttl,
        force=args.force,
    )
    print(f"захвачено: {lease.client_id}  ttl: {lease.ttl_seconds}s")
    return EXIT_OK


async def _cmd_release(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    await beta_release(
        store, SessionId(args.session), client_id=ClientId(args.client_id), now=_now()
    )
    print("отпущено")
    return EXIT_OK


async def _cmd_pin_add(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    pin = await add_pin(
        store,
        SessionId(args.session),
        args.text,
        client_id=ClientId(args.client_id),
        now=_now(),
        supersedes=PinId(args.supersedes) if args.supersedes else None,
    )
    print(f"пин: {pin.id}")
    return EXIT_OK


async def _cmd_pin_list(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    records = await store.read(SessionId(args.session))
    superseded = {
        str(record.payload.get("supersedes"))
        for record in records
        if record.kind is Kind.PIN and record.payload.get("supersedes")
    }
    active = [
        record.payload
        for record in records
        if record.kind is Kind.PIN and str(record.payload.get("pin_id")) not in superseded
    ]
    if not active:
        print("пинов нет")
        return EXIT_OK
    for pin in active:
        print(f"{pin['pin_id']}  {pin['text']}")
    return EXIT_OK


async def _cmd_verify(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    index = open_index(store_root(args.root))
    if args.rebuild_index:
        count = index.rebuild()
        print(f"индекс пересобран: сессий {count}")
    problems = await verify_session(store, SessionId(args.session), index=index, now=_now())
    print(_render_problems(problems))
    return EXIT_OK if not problems else EXIT_PROBLEMS


async def _cmd_turn_add(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    author = TurnAuthor(args.author)
    if author is TurnAuthor.AGENT and not args.frame:
        raise ValueError("для ответа агента нужен --frame")
    turn = await add_turn(
        store,
        SessionId(args.session),
        args.text,
        author=author,
        now=_now(),
        parent_id=TurnId(args.parent) if args.parent else None,
        frame_id=args.frame,
    )
    print(f"турн: {turn.id}  ветка: {turn.branch}")
    return EXIT_OK


async def _cmd_line(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    session_id = SessionId(args.session)
    records = await store.read(session_id)
    turns = build_line(records, session_id, tip=TurnId(args.tip) if args.tip else None)
    if not turns:
        print("турнов нет")
        return EXIT_OK
    for index, turn in enumerate(turns, 1):
        preview = " ".join(turn.text.split())[:70]
        print(f"{position(turn, index)}  {preview}")
    return EXIT_OK


async def _cmd_summary_list(args: argparse.Namespace) -> int:
    summaries = open_summaries(store_root(args.root))
    items = await summaries.list()
    if not items:
        print("выжимок нет")
        return EXIT_OK
    for item in items:
        turns = " ".join(str(turn) for turn in item.turns)
        print(f"{item.id}  из {item.source_session}  турнов {len(item.turns)}: {turns}")
    return EXIT_OK


async def _cmd_summary_show(args: argparse.Namespace) -> int:
    summaries = open_summaries(store_root(args.root))
    item = await summaries.get(SummaryId(args.summary))
    print(f"{item.id}  из {item.source_session}  ratio: {item.ratio}")
    print(f"снимок: tip={item.snapshot.tip} mode={item.snapshot.context_mode}")
    print(f"турны: {' '.join(str(turn) for turn in item.turns)}")
    print("---")
    print(item.text)
    return EXIT_OK


async def _cmd_summary_make(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    summaries = open_summaries(store_root(args.root))
    session_id = SessionId(args.session)
    records = await store.read(session_id)
    turns_line = build_line(records, session_id)
    wanted = [int(token) for token in args.turns.replace(",", " ").split()]
    if any(index < 1 or index > len(turns_line) for index in wanted):
        raise ValueError(f"позиции должны быть в 1..{len(turns_line)}")
    selected = [turns_line[index - 1].id for index in wanted]

    runner = None
    if args.runner_cmd:

        async def runner(prompt: str) -> str:  # noqa: ANN202 - замыкание
            process = await asyncio.create_subprocess_shell(
                args.runner_cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            out, err = await process.communicate(prompt.encode())
            if process.returncode != 0:
                raise RuntimeError(f"раннер упал: {err.decode()[:200]}")
            return out.decode()

    summary, prompt = await make_range_summary(
        store,
        summaries,
        session_id,
        turns=selected,
        runner=runner,
        client_id=args.client_id,
        now=_now(),
        ratio=args.ratio,
    )
    if summary is None:
        print("--- промпт (раннер не задан, ничего не сохранено) ---")
        print(prompt)
        return EXIT_OK
    print(f"выжимка: {summary.id}  турнов: {len(summary.turns)}")
    return EXIT_OK


async def _cmd_attach(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    session_id = SessionId(args.session)
    records = await store.read(session_id)
    turns_line = build_line(records, session_id)
    index = int(args.before)
    if index < 1 or index > len(turns_line):
        raise ValueError(f"позиция должна быть в 1..{len(turns_line)}")
    await attach_summary(
        store,
        session_id,
        SummaryId(args.summary),
        before_turn=turns_line[index - 1].id,
        client_id=args.client_id,
        now=_now(),
        detach=args.detach,
    )
    print(("отвязано" if args.detach else "привязано") + f": {args.summary}")
    return EXIT_OK


async def _cmd_note(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    dyn = await write_summary(
        store,
        SessionId(args.session),
        at_turn=TurnId(args.turn),
        text=args.text,
        client_id=args.client_id,
        now=_now(),
    )
    print(f"выжимка: {dyn.id}  автор: {dyn.author}")
    return EXIT_OK


async def _cmd_context(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    assembled = await build_context(
        store,
        SessionId(args.session),
        task=args.task or "",
        tools=args.tools or "",
        identity=args.identity or "",
        window=args.window,
        summaries=open_summaries(store_root(args.root)),
    )
    print(f"frame_id: {assembled.frame_id}")
    print(f"символов: {len(assembled.prompt)}  окно: {args.window}")
    if args.print_prompt:
        print(assembled.prompt)
    return EXIT_OK


def _render_problems(problems: Sequence[Problem]) -> str:
    if not problems:
        return "проверка: чисто"
    lines = [f"проверка: нарушений {len(problems)}"]
    lines.extend(f"  [{problem.kind}] {problem.detail}" for problem in problems)
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Собрать парсер команд."""
    parser = argparse.ArgumentParser(prog="lar", description="LarStore: сессии и контекст")
    parser.add_argument(
        "--version", action="version", version=f"larstore {mu_contract.__version__}"
    )
    parser.add_argument("--root", help="корень хранилища (по умолчанию $LAR_HOME)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="создать хранилище")

    session = sub.add_parser("session", help="сессии").add_subparsers(
        dest="session_command", required=True
    )
    new = session.add_parser("new", help="создать сессию")
    new.add_argument("--role", required=True)
    new.add_argument("--cwd", required=True)
    new.add_argument("--project")
    new.add_argument("--mode", choices=["dynamic", "static"], default="dynamic")
    new.add_argument("--id")
    session.add_parser("list", help="список сессий")
    show = session.add_parser("show", help="карточка сессии")
    show.add_argument("session")

    acquire = sub.add_parser("acquire", help="захватить сессию")
    acquire.add_argument("session")
    acquire.add_argument("--client-id", required=True)
    acquire.add_argument("--ttl", type=int, default=300)
    acquire.add_argument("--force", action="store_true")

    release = sub.add_parser("release", help="отпустить сессию")
    release.add_argument("session")
    release.add_argument("--client-id", required=True)

    pin = sub.add_parser("pin", help="пины").add_subparsers(dest="pin_command", required=True)
    pin_add = pin.add_parser("add", help="добавить пин")
    pin_add.add_argument("session")
    pin_add.add_argument("--text", required=True)
    pin_add.add_argument("--client-id", required=True)
    pin_add.add_argument("--supersedes")
    pin_list = pin.add_parser("list", help="активные пины")
    pin_list.add_argument("session")

    turn = sub.add_parser("turn", help="турны").add_subparsers(dest="turn_command", required=True)
    turn_add = turn.add_parser("add", help="добавить турн")
    turn_add.add_argument("session")
    turn_add.add_argument("--text", required=True)
    turn_add.add_argument("--author", choices=["user", "agent"], default="user")
    turn_add.add_argument("--parent")
    turn_add.add_argument("--frame")

    line = sub.add_parser("line", help="линия диалога")
    line.add_argument("session")
    line.add_argument("--tip")

    note = sub.add_parser("note", help="улучшить выжимку турна")
    note.add_argument("session")
    note.add_argument("--turn", required=True)
    note.add_argument("--text", required=True)
    note.add_argument("--client-id", required=True)

    summary = sub.add_parser("summary", help="выжимки диапазона").add_subparsers(
        dest="summary_command", required=True
    )
    summary.add_parser("list", help="список выжимок")
    show = summary.add_parser("show", help="показать выжимку")
    show.add_argument("summary")
    make = summary.add_parser("make", help="сделать выжимку из диапазона")
    make.add_argument("session")
    make.add_argument("--turns", required=True, help="позиции через запятую: 1,2,3")
    make.add_argument("--ratio", type=float)
    make.add_argument("--client-id", required=True)
    make.add_argument("--runner-cmd", help="команда-раннер, промпт в stdin")

    attach = sub.add_parser("attach", help="привязать выжимку к сообщению")
    attach.add_argument("session")
    attach.add_argument("--summary", required=True)
    attach.add_argument("--before", required=True, help="позиция сообщения в линии")
    attach.add_argument("--client-id", required=True)
    attach.add_argument("--detach", action="store_true")

    context = sub.add_parser("context", help="собрать контекст сессии")
    context.add_argument("session")
    context.add_argument("--window", type=int, default=DEFAULT_WINDOW)
    context.add_argument("--task", default="")
    context.add_argument("--tools", default="")
    context.add_argument("--identity", default="")
    context.add_argument("--print-prompt", action="store_true")

    verify = sub.add_parser("verify", help="проверить инварианты")
    verify.add_argument("session")
    verify.add_argument("--rebuild-index", action="store_true")
    return parser


HANDLERS = {
    ("init", None): _cmd_init,
    ("session", "new"): _cmd_session_new,
    ("session", "list"): _cmd_session_list,
    ("session", "show"): _cmd_session_show,
    ("acquire", None): _cmd_acquire,
    ("release", None): _cmd_release,
    ("pin", "add"): _cmd_pin_add,
    ("pin", "list"): _cmd_pin_list,
    ("turn", "add"): _cmd_turn_add,
    ("note", None): _cmd_note,
    ("summary", "list"): _cmd_summary_list,
    ("summary", "show"): _cmd_summary_show,
    ("summary", "make"): _cmd_summary_make,
    ("attach", None): _cmd_attach,
    ("line", None): _cmd_line,
    ("context", None): _cmd_context,
    ("verify", None): _cmd_verify,
}


def main(argv: Sequence[str] | None = None) -> int:
    """Точка входа CLI; возвращает код выхода."""
    args = build_parser().parse_args(argv)
    sub_command = (
        getattr(args, "session_command", None)
        or getattr(args, "pin_command", None)
        or getattr(args, "turn_command", None)
        or getattr(args, "summary_command", None)
    )
    key = (args.command, sub_command)
    handler = HANDLERS.get(key)
    if handler is None:
        print(f"неизвестная команда: {key}", file=sys.stderr)
        return EXIT_ERROR
    try:
        return asyncio.run(handler(args))
    except (
        StoreNotInitializedError,
        UnknownSessionError,
        SessionExistsError,
        SessionBusyError,
        LeaseMismatchError,
        KeyError,
        ValueError,
    ) as error:
        print(f"ошибка: {error}", file=sys.stderr)
        return EXIT_ERROR
