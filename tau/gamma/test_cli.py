"""CLI: сценарий «создать → захватить → пин → проверить» из терминала."""

from __future__ import annotations

from pathlib import Path

import pytest

from larstore.gamma.public.cli import main

CLIENT = "c_test"


def run(tmp_path: Path, *args: str) -> int:
    return main(["--root", str(tmp_path), *args])


def test_init_creates_store(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(tmp_path, "init") == 0
    assert "хранилище" in capsys.readouterr().out
    assert (tmp_path / "store.toml").exists()


def test_init_is_idempotent(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, "init")
    capsys.readouterr()
    assert run(tmp_path, "init") == 0
    assert "schema" in capsys.readouterr().out


def test_session_new_then_list(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, "init")
    assert run(tmp_path, "session", "new", "--role", "work", "--cwd", str(tmp_path)) == 0
    capsys.readouterr()
    assert run(tmp_path, "session", "list") == 0
    assert "work" in capsys.readouterr().out


def test_show_reports_records_and_lease(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, "init")
    run(tmp_path, "session", "new", "--role", "work", "--cwd", str(tmp_path), "--id", "s_x")
    capsys.readouterr()
    assert run(tmp_path, "session", "show", "s_x") == 0
    output = capsys.readouterr().out
    assert "записей: 1" in output
    assert "lease: нет" in output


def test_pin_requires_lease(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, "init")
    run(tmp_path, "session", "new", "--role", "work", "--cwd", str(tmp_path), "--id", "s_x")
    capsys.readouterr()
    code = run(tmp_path, "pin", "add", "s_x", "--text", "без таблиц", "--client-id", CLIENT)
    assert code == 2
    assert "lease" in capsys.readouterr().err


def test_full_scenario(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, "init")
    run(tmp_path, "session", "new", "--role", "work", "--cwd", str(tmp_path), "--id", "s_x")
    assert run(tmp_path, "acquire", "s_x", "--client-id", CLIENT) == 0
    assert run(tmp_path, "pin", "add", "s_x", "--text", "без таблиц", "--client-id", CLIENT) == 0
    capsys.readouterr()
    assert run(tmp_path, "pin", "list", "s_x") == 0
    assert "без таблиц" in capsys.readouterr().out
    assert run(tmp_path, "verify", "s_x") == 0
    assert "чисто" in capsys.readouterr().out


def test_verify_detects_index_mismatch(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, "init")
    run(tmp_path, "session", "new", "--role", "work", "--cwd", str(tmp_path), "--id", "s_x")
    run(tmp_path, "acquire", "s_x", "--client-id", CLIENT)
    run(tmp_path, "verify", "s_x", "--rebuild-index")
    run(tmp_path, "pin", "add", "s_x", "--text", "ещё", "--client-id", CLIENT)
    capsys.readouterr()
    assert run(tmp_path, "verify", "s_x") == 1
    assert "index_mismatch" in capsys.readouterr().out


def test_unknown_session_is_an_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, "init")
    capsys.readouterr()
    assert run(tmp_path, "session", "show", "s_nope") == 2
    assert "ошибка" in capsys.readouterr().err


def test_verify_on_unknown_session_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(tmp_path, "init")
    capsys.readouterr()
    assert run(tmp_path, "verify", "s_nope") == 2
    assert "ошибка" in capsys.readouterr().err


def test_context_assembles_with_frame_id(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(tmp_path, "init")
    run(tmp_path, "session", "new", "--role", "work", "--cwd", str(tmp_path), "--id", "s_x")
    run(tmp_path, "acquire", "s_x", "--client-id", CLIENT)
    run(tmp_path, "pin", "add", "s_x", "--text", "без таблиц", "--client-id", CLIENT)
    capsys.readouterr()
    assert run(tmp_path, "context", "s_x", "--task", "сделай", "--print-prompt") == 0
    output = capsys.readouterr().out
    assert "frame_id: ctx-1@" in output
    assert "## pins" in output
    assert "без таблиц" in output


def test_context_includes_active_pins_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(tmp_path, "init")
    run(tmp_path, "session", "new", "--role", "work", "--cwd", str(tmp_path), "--id", "s_x")
    run(tmp_path, "acquire", "s_x", "--client-id", CLIENT)
    run(tmp_path, "pin", "add", "s_x", "--text", "старое", "--client-id", CLIENT)
    capsys.readouterr()
    run(tmp_path, "pin", "list", "s_x")
    superseded_id = capsys.readouterr().out.split()[0]
    run(
        tmp_path,
        "pin",
        "add",
        "s_x",
        "--text",
        "новое",
        "--client-id",
        CLIENT,
        "--supersedes",
        superseded_id,
    )
    capsys.readouterr()
    assert run(tmp_path, "pin", "list", "s_x") == 0
    listed = capsys.readouterr().out
    assert "новое" in listed
    assert "старое" not in listed


def test_turn_add_and_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, "init")
    run(tmp_path, "session", "new", "--role", "work", "--cwd", str(tmp_path), "--id", "s_x")
    assert run(tmp_path, "turn", "add", "s_x", "--text", "вопрос") == 0
    assert (
        run(
            tmp_path,
            "turn",
            "add",
            "s_x",
            "--text",
            "ответ",
            "--author",
            "agent",
            "--frame",
            "ctx-1@a",
        )
        == 0
    )
    capsys.readouterr()
    assert run(tmp_path, "line", "s_x") == 0
    output = capsys.readouterr().out
    assert "1u" in output and "2a" in output


def test_agent_turn_requires_frame(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, "init")
    run(tmp_path, "session", "new", "--role", "work", "--cwd", str(tmp_path), "--id", "s_x")
    capsys.readouterr()
    assert run(tmp_path, "turn", "add", "s_x", "--text", "ответ", "--author", "agent") == 2
    assert "frame" in capsys.readouterr().err


def test_line_on_empty_session(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, "init")
    run(tmp_path, "session", "new", "--role", "work", "--cwd", str(tmp_path), "--id", "s_x")
    capsys.readouterr()
    assert run(tmp_path, "line", "s_x") == 0
    assert "турнов нет" in capsys.readouterr().out


def _dialog(tmp_path: Path) -> None:
    run(tmp_path, "init")
    run(tmp_path, "session", "new", "--role", "work", "--cwd", str(tmp_path), "--id", "s_x")
    run(tmp_path, "acquire", "s_x", "--client-id", CLIENT)
    run(tmp_path, "turn", "add", "s_x", "--text", "без таблиц")
    run(tmp_path, "turn", "add", "s_x", "--text", "ок", "--author", "agent", "--frame", "ctx-1@a")
    run(tmp_path, "turn", "add", "s_x", "--text", "теперь отчёт")


def test_summary_list_empty(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(tmp_path, "init")
    capsys.readouterr()
    assert run(tmp_path, "summary", "list") == 0
    assert "выжимок нет" in capsys.readouterr().out


def test_summary_make_dry_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _dialog(tmp_path)
    capsys.readouterr()
    assert run(tmp_path, "summary", "make", "s_x", "--turns", "1,2", "--client-id", CLIENT) == 0
    output = capsys.readouterr().out
    assert "раннер не задан" in output
    assert "Сожми выделенные сообщения" in output


def test_summary_make_with_runner_then_show(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _dialog(tmp_path)
    code = run(
        tmp_path,
        "summary",
        "make",
        "s_x",
        "--turns",
        "1,2",
        "--ratio",
        "0.3",
        "--client-id",
        CLIENT,
        "--runner-cmd",
        "cat >/dev/null; echo 'решили: без таблиц'",
    )
    assert code == 0
    assert "выжимка:" in capsys.readouterr().out
    assert run(tmp_path, "summary", "list") == 0
    listed = capsys.readouterr().out
    assert "турнов 2" in listed
    summary_id = listed.split()[0]
    assert run(tmp_path, "summary", "show", summary_id) == 0
    assert "решили: без таблиц" in capsys.readouterr().out


def test_attach_and_detach_change_context(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _dialog(tmp_path)
    run(
        tmp_path,
        "summary",
        "make",
        "s_x",
        "--turns",
        "1,2",
        "--client-id",
        CLIENT,
        "--runner-cmd",
        "cat >/dev/null; echo 'решили: без таблиц'",
    )
    capsys.readouterr()
    run(tmp_path, "summary", "list")
    summary_id = capsys.readouterr().out.split()[0]

    assert (
        run(
            tmp_path,
            "attach",
            "s_x",
            "--summary",
            summary_id,
            "--before",
            "3",
            "--client-id",
            CLIENT,
        )
        == 0
    )
    capsys.readouterr()
    run(tmp_path, "context", "s_x", "--task", "x", "--print-prompt")
    assert "--- выжимка" in capsys.readouterr().out

    assert (
        run(
            tmp_path,
            "attach",
            "s_x",
            "--summary",
            summary_id,
            "--before",
            "3",
            "--client-id",
            CLIENT,
            "--detach",
        )
        == 0
    )
    capsys.readouterr()
    run(tmp_path, "context", "s_x", "--task", "x", "--print-prompt")
    assert "--- выжимка" not in capsys.readouterr().out


def test_summary_turns_out_of_range(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _dialog(tmp_path)
    capsys.readouterr()
    assert run(tmp_path, "summary", "make", "s_x", "--turns", "9", "--client-id", CLIENT) == 2
    assert "ошибка" in capsys.readouterr().err
