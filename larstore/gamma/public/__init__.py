"""Публичный API модуля gamma: CLI как клиент хранилища."""

from __future__ import annotations

from larstore.gamma.public.cli import build_parser as build_parser
from larstore.gamma.public.cli import main as main

__all__ = ["build_parser", "main"]
