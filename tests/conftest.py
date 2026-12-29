"""Tests run the real tool with its database, key, and log in a temporary folder.

The variables are forced before importing the settings, so the suite can never touch
the data of the project.
"""

import logging
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import pytest

_WORKDIR = Path(tempfile.mkdtemp(prefix="integrity-check-tests-"))


def _state(folder: Path) -> dict[str, str]:
    return {
        "INTEGRITY_ENV_FILE": str(_WORKDIR / "empty.env"),
        "INTEGRITY_LOG_DIRECTORY": str(folder / "own-log"),
        "INTEGRITY_DB_PATH": str(folder / "data" / "integrity.db"),
        "INTEGRITY_KEY_PATH": str(folder / "secrets" / "baseline_hmac.key"),
    }


for _name in list(os.environ):
    if _name.startswith("INTEGRITY_"):
        del os.environ[_name]
os.environ.update(_state(_WORKDIR))
(_WORKDIR / "empty.env").touch()

from src.cli import main  # noqa: E402
from src.config.database import close_database  # noqa: E402
from src.config.settings import (  # noqa: E402
    get_database_settings,
    get_integrity_settings,
    get_log_settings,
)
from src.utils.logger import setup_logger  # noqa: E402

Row = tuple[bytes, str, int, str]


@dataclass(frozen=True)
class Result:
    code: int
    out: str
    err: str


def reset_caches() -> None:
    close_database()
    for getter in (get_log_settings, get_database_settings, get_integrity_settings):
        getter.cache_clear()
    root_logger = logging.getLogger()
    for handler in root_logger.handlers[:]:
        if (handler.get_name() or "").startswith("integrity-check-"):
            root_logger.removeHandler(handler)
            handler.close()


def start_loggers() -> None:
    """The modules did it on import, with the settings of that moment."""
    for name in (
        "cli",
        "services.integrity_service",
        "utils.seal",
        "config.migrations",
    ):
        setup_logger(f"src.{name}", get_log_settings())


@dataclass
class Tool:
    """The command line, with the state it keeps and a folder of logs to protect."""

    root: Path
    capsys: pytest.CaptureFixture[str]
    monkeypatch: pytest.MonkeyPatch
    logs: Path = field(init=False)

    def __post_init__(self) -> None:
        self.logs = self.root / "logs"
        self.logs.mkdir()

    @property
    def database(self) -> Path:
        return Path(os.environ["INTEGRITY_DB_PATH"])

    @property
    def key(self) -> Path:
        return Path(os.environ["INTEGRITY_KEY_PATH"])

    @property
    def own_log(self) -> Path:
        return Path(os.environ["INTEGRITY_LOG_DIRECTORY"]) / "app.log"

    def run(self, *arguments: str | Path) -> Result:
        self.capsys.readouterr()
        for handler in logging.getLogger().handlers:
            # pytest opens another stderr between the fixtures and the test.
            if handler.get_name() == "integrity-check-console":
                assert isinstance(handler, logging.StreamHandler)
                handler.stream = sys.stderr
        try:
            code = main([str(argument) for argument in arguments])
        except SystemExit as error:  # argparse
            code = error.code if isinstance(error.code, int) else 2
        captured = self.capsys.readouterr()
        return Result(code, captured.out, captured.err)

    def configure(self, **variables: str | Path) -> None:
        for name, value in variables.items():
            self.monkeypatch.setenv(name, str(value))
        reset_caches()
        start_loggers()

    def write(self, name: str, content: bytes = b"first line\n") -> Path:
        path = self.logs / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def sql(self, statement: str, *values: object) -> None:
        close_database()
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute(statement, values)

    def rows(self) -> list[Row]:
        if not self.database.exists():
            return []
        with closing(sqlite3.connect(self.database)) as connection:
            found: list[Row] = connection.execute(
                "SELECT path, sha256, size_bytes, recorded_at FROM baseline_files"
                " ORDER BY path"
            ).fetchall()
        return found

    def recorded(self) -> set[Path]:
        return {Path(os.fsdecode(row[0])) for row in self.rows()}

    def snapshot(self) -> tuple[list[Row], list[tuple[object, ...]]]:
        """The whole baseline, to prove that a refused command changed nothing."""
        with closing(sqlite3.connect(self.database)) as connection:
            seal = connection.execute("SELECT * FROM baseline_seal").fetchall()
        return self.rows(), seal


@pytest.fixture
def tool(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Tool]:
    root = tmp_path.resolve()
    umask = os.umask(0o077)
    for name, value in _state(root).items():
        monkeypatch.setenv(name, value)
    reset_caches()
    start_loggers()
    yield Tool(root, capsys, monkeypatch)
    reset_caches()
    os.umask(umask)


@pytest.fixture
def link() -> Callable[[Path, Path], None]:
    """Create a link; for a folder, a junction needs no privilege on Windows."""

    def create(path: Path, target: Path) -> None:
        try:
            path.symlink_to(target, target_is_directory=target.is_dir())
        except OSError:
            if sys.platform != "win32" or not target.is_dir():
                pytest.skip("this account cannot create symbolic links")
            import _winapi

            _winapi.CreateJunction(str(target), str(path))

    return create


def _can_read(path: Path) -> bool:
    try:
        if path.is_dir():
            os.listdir(path)
        else:
            path.read_bytes()
    except PermissionError:
        return False
    return True


@contextmanager
def _deny(path: Path) -> Iterator[None]:
    if sys.platform == "win32":
        everyone = "*S-1-1-0"
        icacls = ["icacls", str(path)]
        subprocess.run(
            [*icacls, "/deny", f"{everyone}:(RD)"], check=True, capture_output=True
        )
        try:
            if _can_read(path):
                # An administrator with the backup privilege, as in GitHub Actions.
                pytest.skip("this account reads what is denied")
            yield
        finally:
            subprocess.run(
                [*icacls, "/remove:d", everyone], check=True, capture_output=True
            )
        return
    if os.geteuid() == 0:
        pytest.skip("root reads everything")
    mode = stat.S_IMODE(path.stat().st_mode)
    path.chmod(0)
    try:
        yield
    finally:
        path.chmod(mode)


@pytest.fixture
def unreadable() -> Callable[[Path], object]:
    """Real permissions, so nothing depends on how the tool opens files."""
    return _deny
