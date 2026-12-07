"""Точка входа проекта: CLI хранилища."""

from __future__ import annotations

import sys

from larstore.psi.contracts.gamma import main as cli_main


def main() -> None:
    """Запустить CLI и выйти с его кодом."""
    raise SystemExit(cli_main(sys.argv[1:]))


if __name__ == "__main__":
    main()
