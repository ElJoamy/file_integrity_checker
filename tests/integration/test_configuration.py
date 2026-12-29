"""Configuration mistakes stop the tool instead of changing what it does."""

import os
import sqlite3
import subprocess
import sys
from contextlib import closing

import pytest

from src.config.settings import PROJECT_ROOT
from tests.conftest import Tool


def _start(
    tool: Tool, content: bytes | None, *arguments: str
) -> subprocess.CompletedProcess[str]:
    """Run in another process, because the .env file is chosen on import."""
    env = tool.root / "chosen.env"
    if content is not None:
        env.write_bytes(content)
    return subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "launcher.py"), *arguments],
        env={**os.environ, "INTEGRITY_ENV_FILE": str(env)},
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"INTEGRITY_EXCLUDE_PATERNS=*.log\n", "INTEGRITY_EXCLUDE_PATERNS"),
        (b"INTEGRITY_LOG_MAX_BYTES=few\n", "INTEGRITY_LOG_MAX_BYTES"),
        (b"INTEGRITY_INCLUDE_PATTERNS=\n", "INTEGRITY_INCLUDE_PATTERNS"),
        (b"INTEGRITY_DB_BUSY_TIMEOUT_SECONDS=0\n", "INTEGRITY_DB_BUSY"),
        ("INTEGRITY_LOG_FILENAME=año.log\n".encode("latin-1"), "UTF-8"),
        (None, "INTEGRITY_ENV_FILE"),
    ],
    ids=[
        "misspelled",
        "wrong type",
        "empty",
        "out of range",
        "not UTF-8",
        "missing file",
    ],
)
def test_a_wrong_env_file_is_explained(
    tool: Tool, content: bytes | None, message: str
) -> None:
    result = _start(tool, content, "init", str(tool.write("app.log")))

    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr.startswith("Error: Invalid configuration: ")
    assert message in result.stderr
    assert not tool.database.exists()


def test_the_env_file_is_used(tool: Tool) -> None:
    tool.write("app.log")
    tool.write("skipped.tmp")

    result = _start(tool, b"INTEGRITY_EXCLUDE_PATTERNS=*.tmp\n", "init", str(tool.logs))

    assert "Files recorded: 1" in result.stdout


def test_a_misspelled_variable_is_rejected(tool: Tool) -> None:
    tool.monkeypatch.setenv("INTEGRITY_KEYPATH", "x")

    result = _start(tool, b"", "check", str(tool.logs))

    assert result.returncode == 2
    assert "unknown variables: INTEGRITY_KEYPATH" in result.stderr


def test_variables_of_other_projects_are_ignored(tool: Tool) -> None:
    other = tool.root / "other.db"
    tool.configure(DB_PATH=other, APP_LOG_LEVEL="wrong", ENV_FILE="missing.env")

    assert tool.run("init", tool.write("app.log")).code == 0
    assert not other.exists()


@pytest.mark.parametrize("command", [["init"], ["init", "--reset"]], ids=" ".join)
def test_the_database_of_another_program_is_never_touched(
    tool: Tool, command: list[str]
) -> None:
    other = tool.root / "other.db"
    with closing(sqlite3.connect(other)) as connection, connection:
        connection.execute("CREATE TABLE customers (name)")
    before = other.read_bytes()
    tool.configure(INTEGRITY_DB_PATH=other)

    result = tool.run(*command, tool.write("app.log"))

    assert (result.code, result.out) == (2, "")
    assert "another program" in result.err
    assert other.read_bytes() == before
