"""Search of the files of a directory."""

import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path

from src.utils.errors import failure_reason


@dataclass(frozen=True)
class Discovery:
    files: list[Path] = field(default_factory=list)
    unreadable: list[tuple[Path, str]] = field(default_factory=list)


def discover(
    directory: Path,
    include: Sequence[str],
    exclude: Sequence[str],
    skip: Callable[[Path], bool],
) -> Discovery:
    """Regular files under the directory. Links are never followed."""
    found = Discovery()
    pending = [directory]
    while pending:
        folder = pending.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    _classify(entry, found, pending, include, exclude, skip)
        except OSError as error:
            found.unreadable.append((folder, failure_reason(error)))
    found.files.sort()
    found.unreadable.sort()
    return found


def _classify(
    entry: os.DirEntry[str],
    found: Discovery,
    pending: list[Path],
    include: Sequence[str],
    exclude: Sequence[str],
    skip: Callable[[Path], bool],
) -> None:
    path = Path(entry.path)
    if sys.platform == "win32" and entry.name.endswith((".", " ")):
        # Windows drops the ending when opening it, and would read another file.
        found.unreadable.append((path, "Name that Windows cannot open"))
        return
    try:
        if entry.is_symlink() or entry.is_junction():
            return
        if entry.is_dir(follow_symlinks=False):
            pending.append(path)
            return
        if not entry.is_file(follow_symlinks=False):
            return
    except OSError as error:
        found.unreadable.append((path, failure_reason(error)))
        return
    if (
        any(fnmatch(entry.name, pattern) for pattern in include)
        and not any(fnmatch(entry.name, pattern) for pattern in exclude)
        and not skip(path)
    ):
        found.files.append(path)
