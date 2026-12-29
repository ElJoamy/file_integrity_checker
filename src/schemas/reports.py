"""Results that the service returns to the command line."""

from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path


class FileStatus(StrEnum):
    UNMODIFIED = "Unmodified"
    MODIFIED = "Modified"
    MISSING = "Missing"
    NEW = "New"
    UNREADABLE = "Unreadable"


@dataclass(frozen=True)
class FileResult:
    path: Path
    status: FileStatus
    detail: str | None = None


@dataclass(frozen=True)
class CheckReport:
    target: Path
    is_directory: bool
    results: list[FileResult]

    def counts(self) -> dict[FileStatus, int]:
        found = Counter(result.status for result in self.results)
        return {status: found[status] for status in FileStatus}

    @property
    def exit_code(self) -> int:
        counts = self.counts()
        if any(
            counts[status]
            for status in (FileStatus.MODIFIED, FileStatus.MISSING, FileStatus.NEW)
        ):
            return 1
        return 2 if counts[FileStatus.UNREADABLE] else 0


@dataclass(frozen=True)
class SaveReport:
    target: Path
    is_directory: bool
    saved: int
    removed: int
    unreadable: list[FileResult]
    # None when nothing changed.
    revision: int | None = None

    @property
    def exit_code(self) -> int:
        return 2 if self.unreadable else 0
