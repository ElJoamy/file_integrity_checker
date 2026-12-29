"""One test per problem found by the security and correctness reviews."""

import os
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

import pytest

from src.config.settings import PROJECT_ROOT
from src.utils.discovery import discover
from tests.conftest import Tool

Link = Callable[[Path, Path], None]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows behavior")


@pytest.fixture
def log(tool: Tool) -> Path:
    path = tool.write("app.log")
    assert tool.run("init", tool.logs).code == 0
    return path


# Security review


@windows_only
def test_the_launcher_ignores_a_python_of_the_current_folder(tool: Tool) -> None:
    (tool.logs / "python.cmd").write_text("@echo PLANTED\n")
    variables = {
        name: value
        for name, value in os.environ.items()
        if name.upper() != "NODEFAULTCURRENTDIRECTORYINEXEPATH"
    }
    variables["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"

    result = subprocess.run(
        [str(PROJECT_ROOT / "integrity-check.cmd"), "init", "."],
        cwd=tool.logs,
        env=variables,
        capture_output=True,
    )

    assert b"PLANTED" not in result.stdout
    assert (result.returncode, result.stdout[:13]) == (0, b"Hashes stored")


def test_checking_nothing_is_not_unmodified(tool: Tool, log: Path) -> None:
    empty = tool.root / "empty"
    empty.mkdir()

    result = tool.run("check", empty)

    assert (result.code, result.out) == (2, "")


def test_a_retargeted_link_to_an_empty_folder_is_not_unmodified(
    tool: Tool, log: Path, link: Link
) -> None:
    empty = tool.root / "empty"
    empty.mkdir()
    alias = tool.root / "alias"
    link(alias, empty)

    assert tool.run("check", alias).code == 2


@windows_only
def test_a_name_that_windows_cannot_open_is_reported(tool: Tool, log: Path) -> None:
    hidden = "\\\\?\\" + str(tool.logs / "archive.")
    os.mkdir(hidden)
    try:
        result = tool.run("check", tool.logs)
    finally:
        os.rmdir(hidden)

    assert result.code == 2
    assert "archive.: Unreadable (Name that Windows cannot open)" in result.out


@windows_only
def test_names_that_differ_only_in_case_are_reported(tool: Tool) -> None:
    folder = tool.logs / "sensitive"
    folder.mkdir()
    enabled = subprocess.run(
        ["fsutil", "file", "setCaseSensitiveInfo", str(folder), "enable"],
        capture_output=True,
    )
    if enabled.returncode:
        pytest.skip("this system has no case-sensitive folders")
    (folder / "app.log").write_bytes(b"one")
    assert tool.run("init", tool.logs).code == 0
    (folder / "APP.log").write_bytes(b"two")

    result = tool.run("check", tool.logs)

    assert result.code == 2
    assert "Another name differs only in case" in result.out


@pytest.mark.parametrize("blocked", ["database", "key"])
def test_a_reset_that_fails_keeps_the_key(
    tool: Tool, log: Path, monkeypatch: pytest.MonkeyPatch, blocked: str
) -> None:
    key = tool.key.read_bytes()
    real = os.replace

    def replace(source: Path, target: Path) -> None:
        if target == getattr(tool, blocked):
            raise OSError(28, "No space left")
        real(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", replace)
        result = tool.run("init", "--reset", tool.logs)

    assert (result.code, result.out) == (2, "")
    assert tool.key.read_bytes() == key
    assert [path.name for path in tool.key.parent.iterdir()] == [tool.key.name]


def test_a_reset_makes_older_copies_useless(tool: Tool, log: Path) -> None:
    old = tool.root / "old.db"
    shutil.copy(tool.database, old)
    tool.run("init", "--reset", tool.logs)

    shutil.copy(old, tool.database)

    assert tool.run("check", tool.logs).code == 3


@pytest.mark.parametrize("command", ["check", "init", "update"])
def test_an_emptied_or_deleted_database_is_not_a_first_use(
    tool: Tool, log: Path, command: str
) -> None:
    tool.sql("DELETE FROM baseline_files")
    tool.sql("DELETE FROM baseline_seal")
    assert tool.run(command, tool.logs).code == 3

    tool.database.unlink()
    assert tool.run(command, tool.logs).code == 3

    assert tool.run("init", "--reset", tool.logs).code == 0
    assert tool.run("check", tool.logs).code == 0


def test_invalid_text_in_the_database_is_tampering(tool: Tool, log: Path) -> None:
    tool.sql("UPDATE baseline_files SET sha256 = CAST(x'ff' AS TEXT)")

    assert tool.run("check", log).code == 3


def test_only_real_rotations_of_the_own_log_are_skipped(tool: Tool, log: Path) -> None:
    own = tool.logs / "own"
    tool.configure(INTEGRITY_LOG_DIRECTORY=own, INTEGRITY_LOG_BACKUP_COUNT="2")
    tool.run("check", log)
    (own / "app.log.2").write_bytes(b"rotated")
    assert tool.run("check", tool.logs).code == 0

    (own / "app.log.99999").write_bytes(b"hidden")

    assert "app.log.99999: New" in tool.run("check", tool.logs).out


def test_a_link_in_place_of_the_own_log_exempts_nothing(
    tool: Tool, log: Path, link: Link
) -> None:
    target = tool.write("sub/x.log").parent
    tool.configure()  # Closes the log, which Windows cannot delete while open.
    tool.own_log.unlink()
    link(tool.own_log, target)

    assert "x.log: New" in tool.run("check", tool.logs).out


def test_usage_errors_escape_the_arguments(tool: Tool) -> None:
    result = tool.run("check", "a", "b\x1b[2J\nStatus: Unmodified")

    assert result.code == 2
    assert "\x1b" not in result.err
    assert "\nStatus" not in result.err


# Correctness review


def test_a_state_folder_without_access_is_explained(
    tool: Tool, log: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = Path.stat

    def stat(self: Path, *, follow_symlinks: bool = True) -> os.stat_result:
        if self == tool.database:
            raise PermissionError(13, "Permission denied")
        return real(self, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(Path, "stat", stat)

    result = tool.run("check", log)

    assert result.code == 2
    assert "without permission" in result.err


@pytest.mark.parametrize("command", [["update"], ["init", "--force"]], ids=" ".join)
def test_a_file_replaced_by_a_folder(tool: Tool, log: Path, command: list[str]) -> None:
    tool.write("other.log")
    tool.run("update", tool.logs)
    log.unlink()
    log.mkdir()

    result = tool.run("check", tool.logs)
    assert result.code == 1
    assert f"{log}: Modified (No longer a regular file)" in result.out

    assert tool.run(*command, tool.logs).code == 0
    assert tool.run("check", tool.logs).code == 0


def test_a_folder_replaced_by_a_link_can_be_forgotten(tool: Tool, link: Link) -> None:
    log = tool.write("sub/app.log")
    tool.write("other.log")
    tool.run("init", tool.logs)
    log.parent.rename(tool.root / "elsewhere")
    link(log.parent, tool.root / "elsewhere")
    assert tool.run("check", tool.logs).code == 1

    assert "removed: 1" in tool.run("update", tool.logs).out
    assert tool.run("check", tool.logs).code == 0


@windows_only
def test_other_spellings_of_a_windows_path(tool: Tool, log: Path) -> None:
    assert tool.run("check", f"{tool.logs}\\").code == 0
    assert tool.run("check", f'{tool.logs}"').code == 0
    assert tool.run("check", f"\\\\?\\{tool.logs}").code == 0
    assert tool.run("check", f"\\\\?\\{log}").code == 0


def test_the_log_only_says_saved_after_saving(tool: Tool, log: Path) -> None:
    tool.configure(INTEGRITY_DB_BUSY_TIMEOUT_SECONDS="1")
    with closing(sqlite3.connect(tool.database, isolation_level=None)) as reader:
        # A reader lets the update start, but not commit.
        reader.execute("BEGIN")
        reader.execute("SELECT * FROM baseline_files").fetchall()
        result = tool.run("update", log)

    assert (result.code, result.out) == (2, "")
    assert "operation=update" not in tool.own_log.read_text(encoding="utf-8")


def test_a_first_init_that_cannot_commit_can_be_repeated(
    tool: Tool, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.repositories import baseline_repository

    def fail(*_: object) -> None:
        raise RuntimeError

    path = tool.write("app.log")
    with monkeypatch.context() as patch:
        patch.setattr(baseline_repository, "save_seal", fail)
        assert tool.run("init", path).code == 2
    assert not tool.key.exists()

    assert tool.run("init", path).code == 0


def test_the_launcher_never_exits_with_1_when_it_cannot_start(tmp_path: Path) -> None:
    shutil.copy(PROJECT_ROOT / "launcher.py", tmp_path)
    (tmp_path / "src" / "config").mkdir(parents=True)
    (tmp_path / "src" / "config" / "settings.py").write_text(
        "def validate_runtime_settings():\n    pass\n"
    )
    (tmp_path / "src" / "utils").mkdir()
    (tmp_path / "src" / "utils" / "errors.py").write_text(
        "class InvalidConfigurationError(Exception):\n    pass\n"
    )
    (tmp_path / "src" / "cli.py").write_text("from enum import Nothing\n")

    result = subprocess.run(
        [sys.executable, str(tmp_path / "launcher.py"), "check", "x"],
        capture_output=True,
    )

    assert result.returncode == 2
    assert b"Traceback" not in result.stderr


def test_a_difference_is_printed_once_and_without_colors(tool: Tool, log: Path) -> None:
    log.write_bytes(b"changed")

    result = tool.run("check", log)

    assert (result.out, result.err) == ("Status: Modified (Hash mismatch)\n", "")
    assert "Discrepancy" in tool.own_log.read_text(encoding="utf-8")
    tool.configure(INTEGRITY_LOG_CONSOLE_LEVEL="WARNING")
    assert "\x1b" not in tool.run("check", log).err


def test_a_file_that_disappears_during_the_search_is_reported(
    tool: Tool, monkeypatch: pytest.MonkeyPatch
) -> None:
    from src.services import integrity_service

    kept, gone = tool.write("kept.log"), tool.write("gone.log")

    def slow(*arguments: object) -> object:
        found = discover(*arguments)  # type: ignore[arg-type]
        gone.unlink(missing_ok=True)
        found.files[:] = sorted({kept, gone})
        return found

    monkeypatch.setattr(integrity_service, "discover", slow)

    result = tool.run("init", tool.logs)

    assert result.code == 2
    assert f"Not recorded: {gone} (" in result.err
