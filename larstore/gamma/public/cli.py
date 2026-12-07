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

from larstore.psi.contracts.alpha import (
    ClientId,
    ContextMode,
    Kind,
    PinId,
    Problem,
    Session,
    SessionId,
    TurnAuthor,
    TurnId,
)
from larstore.psi.contracts.beta import acquire as beta_acquire
from larstore.psi.contracts.beta import add_pin, add_turn, assemble, position, verify_session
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


async def _cmd_context(args: argparse.Namespace) -> int:
    store = open_store(store_root(args.root))
    session_id = SessionId(args.session)
    await store.session(session_id)
    records = await store.read(session_id)
    history: list[str] = []
    effects: list[str] = []
    for record in records:
        if record.kind in {Kind.TURN_USER, Kind.TURN_AGENT} or record.kind is Kind.DYN:
            history.append(str(record.payload.get("text", "")))
        elif record.kind is Kind.EFFECT:
            effects.append(f"{record.payload.get('effect_kind')} {record.payload.get('path')}")
    superseded = {
        str(record.payload.get("supersedes"))
        for record in records
        if record.kind is Kind.PIN and record.payload.get("supersedes")
    }
    pins = [
        str(record.payload.get("text"))
        for record in records
        if record.kind is Kind.PIN and str(record.payload.get("pin_id")) not in superseded
    ]
    assembled = assemble(
        tools=args.tools or "",
        identity=args.identity or "",
        history=history,
        effects=effects,
        pins=pins,
        task=args.task or "",
    )
    print(f"frame_id: {assembled.frame_id}")
    print(
        f"история: {len(history)}  эффекты: {len(effects)}  пины: {len(pins)}"
        f"  символов: {len(assembled.prompt)}"
    )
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

    context = sub.add_parser("context", help="собрать контекст сессии")
    context.add_argument("session")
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
