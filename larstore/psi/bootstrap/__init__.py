"""Сборка контекста проекта.

Пример `Application` удалён при форке: здесь своя сборка.
"""

from larstore.psi.context import Context


def build_context() -> Context:
    """Создать контекст и зарегистрировать модули проекта."""
    return Context()


__all__ = ["build_context"]
