"""The launchers work from any folder and keep the exit code."""

import os
import shutil
import subprocess
import sys
import venv
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from src.config.settings import PROJECT_ROOT
from tests.conftest import Tool

SH = shutil.which("sh")


def _command() -> list[list[str]]:
    commands = [[sys.executable, str(PROJECT_ROOT / "launcher.py")]]
    if SH:
        commands.append([SH, str(PROJECT_ROOT / "integrity-check")])
    if sys.platform == "win32":
        commands.append([str(PROJECT_ROOT / "integrity-check.cmd")])
    return commands


def _run(
    launcher: list[str], *arguments: str, cwd: Path, **variables: str
) -> subprocess.CompletedProcess[bytes]:
    path = f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"
    return subprocess.run(
        [*launcher, *arguments],
        cwd=cwd,
        env={**os.environ, "PATH": path, **variables},
        capture_output=True,
        timeout=60,
    )


@pytest.mark.parametrize("launcher", _command(), ids=lambda c: Path(c[-1]).name)
def test_launcher_from_another_folder(tool: Tool, launcher: list[str]) -> None:
    log = tool.write("my logs/syslog")

    stored = _run(launcher, "init", "my logs/syslog", cwd=tool.logs)
    assert (stored.returncode, stored.stdout.split(b"\n")[0].strip()) == (
        0,
        b"Hashes stored successfully.",
    ), stored.stderr
    log.write_bytes(b"changed")
    checked = _run(launcher, "-check", "my logs/syslog", cwd=tool.logs)

    assert checked.returncode == 1
    assert checked.stdout.strip() == b"Status: Modified (Hash mismatch)"


def test_a_console_without_unicode_does_not_stop_the_tool(tool: Tool) -> None:
    tool.run("init", tool.write("syslog"))
    tool.write("日本.log")

    result = _run(
        _command()[0],
        "check",
        str(tool.logs),
        cwd=tool.root,
        PYTHONIOENCODING="ascii",
        PYTHONUTF8="0",
    )

    assert result.returncode == 1
    assert result.stdout.strip().endswith(b"Status: Modified")
    assert b"Traceback" not in result.stderr


def test_parallel_updates_do_not_overwrite_each_other(tool: Tool) -> None:
    tool.run("init", tool.write("syslog"))
    logs = [tool.write(f"new-{number}.log") for number in range(5)]

    with ThreadPoolExecutor() as pool:
        results = list(
            pool.map(
                lambda log: _run(_command()[0], "update", str(log), cwd=tool.root), logs
            )
        )

    assert [result.returncode for result in results] == [0] * 5
    assert tool.recorded() >= set(logs)
    assert tool.run("check", tool.logs).code == 0


def test_a_reader_that_leaves_gives_no_traceback(tool: Tool) -> None:
    tool.run("init", tool.write("syslog"))
    for number in range(300):
        tool.write(f"new-{number}.log")

    with subprocess.Popen(
        [*_command()[0], "check", str(tool.logs)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={**os.environ, "INTEGRITY_LOG_CONSOLE_LEVEL": "CRITICAL"},
    ) as process:
        assert process.stdout and process.stderr
        process.stdout.close()
        errors = process.stderr.read()

    assert process.returncode != 0
    assert b"Traceback" not in errors
    assert b"Exception ignored" not in errors


def _project_with_venv(root: Path) -> None:
    """A copy of the launchers whose tool only says which Python runs it."""
    for name in ("integrity-check", "integrity-check.cmd", "launcher.py"):
        shutil.copy(PROJECT_ROOT / name, root)
    (root / "src" / "config").mkdir(parents=True)
    (root / "src" / "config" / "settings.py").write_text(
        "def validate_runtime_settings():\n    pass\n"
    )
    (root / "src" / "utils").mkdir()
    (root / "src" / "utils" / "errors.py").write_text(
        "class InvalidConfigurationError(Exception):\n    pass\n"
    )
    (root / "src" / "cli.py").write_text(
        "import sys\ndef main():\n    print(sys.prefix, sys.argv[1:])\n    return 3\n"
    )
    venv.create(root / ".venv", symlinks=sys.platform != "win32")


def test_the_launchers_use_the_venv_of_the_project(tmp_path: Path) -> None:
    root = tmp_path / "my project"
    root.mkdir()
    _project_with_venv(root)
    commands = [[SH, str(root / "integrity-check")]] if SH else []
    if sys.platform == "win32":
        commands.append([str(root / "integrity-check.cmd")])

    for command in commands:
        result = subprocess.run(
            [*command, "check", "a b"], cwd=tmp_path, capture_output=True, text=True
        )

        assert result.returncode == 3, result.stderr
        prefix, arguments = result.stdout.strip().split(" [", 1)
        assert Path(prefix).resolve() == (root / ".venv").resolve()
        assert arguments == "'check', 'a b']"


@pytest.mark.skipif(sys.platform == "win32", reason="symbolic links")
def test_the_launcher_works_through_a_link(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    _project_with_venv(root)
    (root / "integrity-check").chmod(0o755)
    (tmp_path / "bin").mkdir()
    link = tmp_path / "bin" / "integrity-check"
    link.symlink_to("../project/integrity-check")

    result = subprocess.run([str(link), "check", "x"], capture_output=True)

    assert result.returncode == 3, result.stderr


def test_shell_launcher_has_unix_line_endings() -> None:
    content = (PROJECT_ROOT / "integrity-check").read_bytes()

    assert content.startswith(b"#!/bin/sh\n")
    assert b"\r" not in content
