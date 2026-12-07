"""Точка входа проекта."""

from larstore.psi.bootstrap import build_context


def main() -> None:
    """Запуск проекта: создаём контекст (дальше — своя логика)."""
    build_context()


if __name__ == "__main__":
    main()
