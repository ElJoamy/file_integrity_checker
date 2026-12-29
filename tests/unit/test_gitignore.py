"""Git must never see a secret, and must see all the code."""

import shutil
import subprocess
from pathlib import Path

import pytest

from src.config.settings import PROJECT_ROOT

PRIVATE = [
    ".env",
    ".env.production",
    ".env.backup",
    "secrets/baseline_hmac.key",
    "data/integrity.db",
    "data/integrity.db-journal",
    "logs/app.log",
    "logs/app.log.1",
]


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_secrets_are_ignored_and_code_is_not(tmp_path: Path) -> None:
    code = [
        path.relative_to(PROJECT_ROOT).as_posix()
        for folder in ("src", "tests", "alembic", "docs")
        for path in (PROJECT_ROOT / folder).rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    ]
    public = [
        *code,
        ".env.example",
        "alembic.ini",
        "integrity-check",
        "integrity-check.cmd",
        "launcher.py",
        "pyproject.toml",
    ]
    # A throwaway repository, so the result depends only on this file.
    shutil.copy(PROJECT_ROOT / ".gitignore", tmp_path)
    subprocess.run(["git", "init", "--quiet"], cwd=tmp_path, check=True)
    result = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin", "-z"],
        cwd=tmp_path,
        input="\0".join([*PRIVATE, *public]).encode(),
        capture_output=True,
    )
    assert result.stdout.decode().split("\0")[:-1] == PRIVATE
