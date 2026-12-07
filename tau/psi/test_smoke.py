"""Смоук форка: пакет и его фасады импортируются, контекст создаётся."""

from __future__ import annotations

import importlib

from larstore.psi import Context
from larstore.psi.bootstrap import build_context

AXES = ("alpha", "beta", "gamma", "delta", "epsilon", "iota", "psi", "sigma", "mu", "zeta")


def test_facades_import() -> None:
    """Каждый модуль пакета импортируется: фасады не ссылаются на снятое."""
    for axis in AXES:
        importlib.import_module(f"larstore.{axis}")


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

    from larstore.sigma._internal.filters import ContextFilter
    from larstore.sigma.public.context import request_id_var, user_id_var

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
