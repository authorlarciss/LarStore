"""Чистка ссылок на примеры после prune-examples (eta/fork_cleanup.py)."""

from __future__ import annotations

from pathlib import Path

from eta.fork_cleanup import BOOTSTRAP_STUB, MAIN_STUB, clean_reexports


def project(tmp_path: Path) -> Path:
    facade = tmp_path / "larstore" / "beta" / "public" / "__init__.py"
    facade.parent.mkdir(parents=True)
    facade.write_text(
        '"""beta."""\n\n'
        "from larstore.beta.public.interfaces import IEventBus as IEventBus\n"
        "from larstore.beta.public.resolver import BetaResolver as BetaResolver\n"
        "from larstore.beta.public.other import Keep as Keep\n\n"
        '__all__ = ["IEventBus", "BetaResolver", "Keep"]\n',
        encoding="utf-8",
    )
    bootstrap = tmp_path / "larstore" / "psi" / "bootstrap" / "__init__.py"
    bootstrap.parent.mkdir(parents=True)
    bootstrap.write_text(
        '"""bootstrap."""\nfrom larstore.psi.application import Application\n\n\n'
        "def build_application() -> Application:\n    return Application()\n",
        encoding="utf-8",
    )
    main = tmp_path / "larstore" / "main.py"
    main.write_text(
        '"""main."""\nfrom larstore.psi.bootstrap import build_application\n\n\n'
        "def main() -> None:\n    build_application()\n",
        encoding="utf-8",
    )
    return tmp_path


def test_facade_reexports_are_removed(tmp_path: Path) -> None:
    """Строки удалённых примеров уходят, чужие реэкспорты остаются."""
    root = project(tmp_path)
    changed = clean_reexports(root)
    facade = (root / "larstore" / "beta" / "public" / "__init__.py").read_text(encoding="utf-8")
    assert "IEventBus" not in facade
    assert "BetaResolver" not in facade
    assert "Keep" in facade
    assert any("beta/public/__init__.py" in item for item in changed)


def test_bootstrap_and_main_become_stubs(tmp_path: Path) -> None:
    """Вместо Application — заготовка build_context, main зовёт её."""
    root = project(tmp_path)
    clean_reexports(root)
    assert (root / "larstore" / "psi" / "bootstrap" / "__init__.py").read_text() == BOOTSTRAP_STUB
    assert (root / "larstore" / "main.py").read_text(encoding="utf-8") == MAIN_STUB


def test_dry_run_changes_nothing(tmp_path: Path) -> None:
    """dry-run только сообщает, какие файлы были бы изменены."""
    root = project(tmp_path)
    before = (root / "larstore" / "main.py").read_text(encoding="utf-8")
    changed = clean_reexports(root, dry_run=True)
    assert changed
    assert (root / "larstore" / "main.py").read_text(encoding="utf-8") == before


def test_empty_all_and_plain_imports(tmp_path: Path) -> None:
    """Пустой `__all__` становится аннотированным, обычный `import` — уходит."""
    facade = tmp_path / "larstore" / "alpha" / "public" / "__init__.py"
    facade.parent.mkdir(parents=True)
    facade.write_text(
        '"""alpha."""\n\nimport larstore.alpha.public.events\nfrom larstore.alpha.public.events import IEvent as IEvent\n\n'
        '__all__ = ["IEvent"]\n',
        encoding="utf-8",
    )
    clean_reexports(tmp_path)
    text = facade.read_text(encoding="utf-8")
    assert "IEvent" not in text
    assert "__all__: list[str] = []" in text


def test_second_run_is_noop(tmp_path: Path) -> None:
    """Повторный прогон ничего не меняет: скрипт идемпотентен."""
    root = project(tmp_path)
    assert clean_reexports(root)
    assert clean_reexports(root) == []


def test_tests_of_examples_are_removed(tmp_path: Path) -> None:
    """Тест, который проверяет пример, вместе с примером и уходит."""
    from eta.fork_cleanup import clean_tests

    keep = tmp_path / "tau" / "beta" / "test_ok.py"
    keep.parent.mkdir(parents=True)
    keep.write_text("def test_ok() -> None:\n    assert True\n", encoding="utf-8")
    example = tmp_path / "tau" / "psi" / "test_smoke.py"
    example.parent.mkdir(parents=True)
    example.write_text(
        "from larstore.psi.bootstrap import build_application\n\n\ndef test_smoke() -> None:\n    build_application()\n",
        encoding="utf-8",
    )

    removed = clean_tests(tmp_path)
    assert str(example.relative_to(tmp_path)) in removed
    assert not example.exists()
    assert keep.exists(), "тесты проекта остаются"


def test_clean_tests_without_tau_and_dry_run(tmp_path: Path) -> None:
    """Нет каталога тестов — пусто; dry-run перечисляет, но не удаляет."""
    from eta.fork_cleanup import clean_tests

    assert clean_tests(tmp_path) == []

    example = tmp_path / "tau" / "psi" / "test_smoke.py"
    example.parent.mkdir(parents=True)
    example.write_text("from larstore.psi.application import Application\n", encoding="utf-8")
    removed = clean_tests(tmp_path, dry_run=True)
    assert str(example.relative_to(tmp_path)) in removed
    assert example.exists(), "dry-run не удаляет"


def test_comment_mention_keeps_test(tmp_path: Path) -> None:
    """Упоминание в комментарии — не повод удалять тест: решают импорты."""
    from eta.fork_cleanup import clean_tests

    keep = tmp_path / "tau" / "psi" / "test_notes.py"
    keep.parent.mkdir(parents=True)
    keep.write_text(
        '"""Проверка контекста: в отличие от Application, тут всё явно."""\n\n'
        "from larstore.psi.context import Context\n\n\ndef test_ctx() -> None:\n    assert Context()\n",
        encoding="utf-8",
    )
    assert clean_tests(tmp_path) == []
    assert keep.exists()


def test_plain_import_and_submodule_are_detected(tmp_path: Path) -> None:
    """`import larstore.psi.application` и подмодуль тоже считаются ссылкой на пример."""
    from eta.fork_cleanup import clean_tests

    tests = tmp_path / "tau" / "psi"
    tests.mkdir(parents=True)
    plain = tests / "test_plain.py"
    plain.write_text("import larstore.psi.application\n", encoding="utf-8")
    sub = tests / "test_sub.py"
    sub.write_text("from larstore.psi.application.core import Application\n", encoding="utf-8")

    removed = clean_tests(tmp_path)
    assert str(plain.relative_to(tmp_path)) in removed
    assert str(sub.relative_to(tmp_path)) in removed


def test_broken_file_is_kept(tmp_path: Path) -> None:
    """Файл, который не парсится, не удаляем — это ошибка форка, а не примера."""
    from eta.fork_cleanup import clean_tests

    broken = tmp_path / "tau" / "test_broken.py"
    broken.parent.mkdir(parents=True)
    broken.write_text("def test(:\n", encoding="utf-8")
    assert clean_tests(tmp_path) == []
    assert broken.exists()
