"""Контракт gamma для внешнего использования (фасад `psi.contracts`)."""

from __future__ import annotations

from larstore.gamma.public import build_parser as build_parser
from larstore.gamma.public import main as main

__all__ = ["build_parser", "main"]
