"""Тесты удаления примеров инфраструктурных паттернов (``eta/prune_examples.py``)."""

from __future__ import annotations

from pathlib import Path

import pytest

from eta.prune_examples import EXAMPLE_FILES, main, prune


def project(tmp_path: Path) -> Path:
    """Проект с полным набором примеров и одним лишним файлом."""
    for relative in EXAMPLE_FILES:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('"""example."""\n', encoding="utf-8")
    keep = tmp_path / "larstore" / "alpha" / "public" / "__init__.py"
    keep.parent.mkdir(parents=True, exist_ok=True)
    keep.write_text('"""public."""\n', encoding="utf-8")
    return tmp_path


def test_dry_run_keeps_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = project(tmp_path)
    removed, missing = prune(root, dry_run=True)
    assert len(removed) == len(EXAMPLE_FILES)
    assert missing == []
    assert (root / EXAMPLE_FILES[0]).is_file(), "dry-run ничего не удаляет"

    main(["--dry-run", "--root", str(root)])
    assert "would remove" in capsys.readouterr().out


def test_prune_removes_examples_only(tmp_path: Path) -> None:
    root = project(tmp_path)
    removed, missing = prune(root)
    assert missing == []
    assert len(removed) == len(EXAMPLE_FILES)
    for relative in EXAMPLE_FILES:
        assert not (root / relative).exists()
    assert (root / "larstore" / "alpha" / "public" / "__init__.py").is_file(), "чужие файлы целы"


def test_missing_examples_are_tolerated(tmp_path: Path) -> None:
    root = project(tmp_path)
    (root / EXAMPLE_FILES[0]).unlink()
    removed, missing = prune(root)
    assert len(removed) == len(EXAMPLE_FILES) - 1
    assert missing == [EXAMPLE_FILES[0]]


def test_report_contains_checklist(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = project(tmp_path)
    assert main(["--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "README.md" in out, "чек-лист ручных правок должен печататься"
    assert "make contracts" in out


def test_empty_project_is_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert f"already absent: {len(EXAMPLE_FILES)}" in out
