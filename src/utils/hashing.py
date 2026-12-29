"""SHA-256 of a regular file, read once and without following links."""

import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from src.utils.paths import same_path

_BLOCK_SIZE = 1024 * 1024
# Some flags only exist on POSIX and others only on Windows. O_NONBLOCK prevents
# waiting forever for the other side of a pipe.
_OPEN_FLAGS = os.O_RDONLY
for _name in ("O_NOFOLLOW", "O_NONBLOCK", "O_CLOEXEC", "O_BINARY", "O_NOINHERIT"):
    _OPEN_FLAGS |= getattr(os, _name, 0)


class SymbolicLinkError(OSError):
    """The file, or a folder that contains it, is now a link."""


class NotRegularFileError(OSError):
    """There is a folder, a pipe, or a device where a file should be."""


@dataclass(frozen=True)
class FileHash:
    sha256: str
    size_bytes: int
    has_more: bool


def hash_file(path: Path, limit: int | None = None) -> FileHash:
    """Hash the file, or its first `limit` bytes and whether there is more.

    Stopping there keeps a log that grew a lot from delaying the whole report.
    """
    descriptor = _open_regular_file(path)
    digest = hashlib.sha256()
    size = 0
    buffer = memoryview(bytearray(_BLOCK_SIZE))
    with open(descriptor, "rb", buffering=0) as file:
        while limit is None or size < limit:
            wanted = _BLOCK_SIZE if limit is None else min(_BLOCK_SIZE, limit - size)
            count = file.readinto(buffer[:wanted])
            if not count:
                break
            digest.update(buffer[:count])
            size += count
        has_more = size == limit and bool(file.read(1))
    return FileHash(digest.hexdigest(), size, has_more)


def _open_regular_file(path: Path) -> int:
    before = _inspect(path)
    descriptor = os.open(path, _OPEN_FLAGS)
    try:
        opened = os.fstat(descriptor)
        # Windows has no O_NOFOLLOW, and a folder can be swapped on any system.
        if not (
            os.path.samestat(before, opened)
            and os.path.samestat(_inspect(path), opened)
        ):
            raise OSError("The file was replaced while it was being opened")
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def _inspect(path: Path) -> os.stat_result:
    if not same_path(Path(os.path.realpath(path.parent)), path.parent):
        raise SymbolicLinkError("Symbolic link")
    status = os.lstat(path)
    if stat.S_ISLNK(status.st_mode) or os.path.isjunction(path):
        raise SymbolicLinkError("Symbolic link")
    if not stat.S_ISREG(status.st_mode):
        raise NotRegularFileError("Not a regular file")
    return status
