"""Access restricted to the owner, on POSIX and on Windows."""

import csv
import os
import subprocess
import sys
from functools import cache
from pathlib import Path


def create_private_directory(path: Path) -> None:
    """Create the folder if it is missing; an existing one is left as it is."""
    if path.is_dir():
        return
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    restrict_to_owner(path)


def restrict_to_owner(path: Path) -> None:
    if sys.platform != "win32":
        path.chmod(0o700 if path.is_dir() else 0o600)
        return
    access = "(OI)(CI)F" if path.is_dir() else "F"
    grant = f"*{_current_sid()}:{access}"
    _run_system_tool("icacls", str(path), "/inheritance:r", "/grant:r", grant)


def is_private(status: os.stat_result) -> bool:
    """Windows always answers yes: there, the tool only sets the permissions."""
    if sys.platform == "win32":
        return True
    return status.st_uid == os.geteuid() and status.st_mode & 0o077 == 0


@cache
def _current_sid() -> str:
    output = _run_system_tool("whoami", "/user", "/fo", "csv", "/nh")
    return next(csv.reader([output.strip()]))[1]


def _run_system_tool(name: str, *arguments: str) -> str:
    # The full path prevents running a program of the current folder.
    system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    result = subprocess.run(  # noqa: S603
        [str(system / f"{name}.exe"), *arguments],
        capture_output=True,
        text=True,
        errors="replace",
        stdin=subprocess.DEVNULL,
        check=False,
    )
    if result.returncode:
        raise PermissionError(f"{name} failed with code {result.returncode}")
    return result.stdout
