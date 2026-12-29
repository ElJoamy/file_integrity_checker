"""Rules of the baseline: what is recorded, compared, and accepted."""

import os
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from src.config.database import (
    SIDE_FILE_SUFFIXES,
    database_exists,
    read_session,
    replacement_engine,
    require_own_database,
    write_session,
)
from src.config.migrations import is_up_to_date, upgrade_database
from src.config.settings import (
    get_database_settings,
    get_integrity_settings,
    get_log_settings,
)
from src.models.baseline_models import BaselineFile
from src.repositories import baseline_repository
from src.schemas.reports import CheckReport, FileResult, FileStatus, SaveReport
from src.utils.clock import utcnow
from src.utils.discovery import Discovery, discover
from src.utils.errors import (
    BaselineAlreadyExistsError,
    BaselineNotInitializedError,
    BaselineStorageError,
    BaselineTamperedError,
    NoLogFilesError,
    TargetNotFoundError,
    failure_reason,
)
from src.utils.hashing import (
    FileHash,
    NotRegularFileError,
    SymbolicLinkError,
    hash_file,
)
from src.utils.logger import setup_logger
from src.utils.paths import (
    display_path,
    is_within,
    literal_target,
    path_key,
    resolve_target,
    same_path,
)
from src.utils.seal import (
    compute_seal,
    create_key,
    discard_key,
    key_exists,
    load_key,
    replacement_key,
    verify_seal,
)

logger = setup_logger(__name__, get_log_settings())


@dataclass(frozen=True)
class _Baseline:
    files: list[BaselineFile]
    revision: int
    key: bytes


@dataclass(frozen=True)
class _Scope:
    """What a command covers: files on disk and files of the baseline."""

    target: Path
    is_directory: bool
    recorded: dict[str, BaselineFile]
    found: Discovery
    belongs_to_tool: bool

    @property
    def paths(self) -> list[Path]:
        paths = {path_key(path): path for path in self.found.files}
        paths.update({key: Path(file.path) for key, file in self.recorded.items()})
        return sorted(paths.values())


@dataclass(frozen=True)
class _Hashes:
    done: dict[Path, FileHash]
    gone: list[Path]
    unreadable: list[FileResult]


def initialize(target: Path, *, force: bool = False, reset: bool = False) -> SaveReport:
    require_own_database()
    if reset:
        return _reset(target)
    if not _baseline_exists():
        # Fails here when there is nothing to record, without leaving an empty database.
        _require_files(_scope(target, []))
    upgrade_database()
    created_key = False
    try:
        with write_session() as session:
            baseline = _load(session)
            scope = _scope(target, baseline.files if baseline else [])
            if scope.recorded and not force:
                raise BaselineAlreadyExistsError
            _require_files(scope)
            hashes = _hash(scope)
            if not hashes.done and not hashes.unreadable:
                raise NoLogFilesError
            if baseline is None:
                baseline = _Baseline([], 0, create_key() if hashes.done else b"")
                created_key = bool(hashes.done)
            report = _save(session, baseline, scope, hashes)
    except BaseException:
        if created_key:
            discard_key()
        raise
    return _log_saved("init", report)


def update(target: Path) -> SaveReport:
    _require_database()
    with write_session() as session:
        baseline = _load(session)
        if baseline is None:
            raise BaselineNotInitializedError
        scope = _scope(target, baseline.files)
        if not scope.recorded:
            _require_files(scope)
        report = _save(session, baseline, scope, _hash(scope))
    return _log_saved("update", report)


def check(target: Path) -> CheckReport:
    _require_database()
    with read_session() as session:
        baseline = _load(session)
    if baseline is None:
        raise BaselineNotInitializedError
    scope = _scope(target, baseline.files)
    if not scope.paths and not scope.found.unreadable:
        # "Unmodified" would be a lie: nothing was compared.
        raise NoLogFilesError
    results = [
        _compare(path, scope.recorded.get(path_key(path))) for path in scope.paths
    ]
    results.extend(_unreadable_folders(scope.found))
    results.sort(key=lambda result: result.path)
    report = CheckReport(scope.target, scope.is_directory, results)
    for result in results:
        if result.status is not FileStatus.UNMODIFIED:
            logger.warning(
                "Discrepancy: path=%s status=%s detail=%s",
                display_path(result.path),
                result.status,
                result.detail or "-",
            )
    logger.info(
        "Checked: target=%s %s revision=%d",
        display_path(scope.target),
        " ".join(f"{name.lower()}={n}" for name, n in report.counts().items()),
        baseline.revision,
    )
    return report


def _reset(target: Path) -> SaveReport:
    scope = _scope(target, [])
    _require_files(scope)
    hashes = _hash(scope)
    if not hashes.done:
        # The previous baseline stays: there is nothing to replace it with.
        report = SaveReport(scope.target, scope.is_directory, 0, 0, hashes.unreadable)
        return _log_saved("init --reset", report)
    # A new key, because the old one may be known and would accept an old copy.
    with replacement_key() as key, replacement_engine() as engine:
        upgrade_database(engine)
        with write_session(engine) as session:
            report = _save(session, _Baseline([], 0, key), scope, hashes)
    return _log_saved("init --reset", report)


def _baseline_exists() -> bool:
    # In this order: another run that starts now creates the database first.
    had_key = key_exists()
    if database_exists():
        return True
    if had_key:
        raise BaselineTamperedError("there is a key, but the database is gone")
    return False


def _require_database() -> None:
    if not _baseline_exists():
        raise BaselineNotInitializedError
    if not is_up_to_date():
        raise BaselineStorageError("the tables are not from this version")


def _require_files(scope: _Scope) -> None:
    if scope.belongs_to_tool or not (scope.paths or scope.found.unreadable):
        raise NoLogFilesError


def _load(session: Session) -> _Baseline | None:
    """Every row, once the seal proves that nobody altered them."""
    try:
        files = baseline_repository.list_files(session)
        seal = baseline_repository.get_seal(session)
        if seal is None:
            if files or key_exists():
                raise BaselineTamperedError("the seal is gone")
            return None
        key = load_key()
        if not verify_seal(key, seal.revision, files, seal.mac):
            raise BaselineTamperedError("the seal does not match")
    except (AttributeError, TypeError, ValueError) as error:
        # SQLite accepts any type in any column.
        raise BaselineTamperedError("a column has an impossible value") from error
    except OperationalError as error:
        if "decode to UTF-8" in str(error.orig):
            raise BaselineTamperedError("a column has invalid text") from error
        raise
    return _Baseline(files, seal.revision, key)


def _scope(raw: Path, files: list[BaselineFile]) -> _Scope:
    target = _locate(raw, files)
    recorded = {
        path_key(file.path): file
        for file in files
        if is_within(Path(file.path), target)
    }
    own_files = _own_files()
    is_folder = os.path.isdir(target)
    if not recorded and not os.path.lexists(target):
        raise TargetNotFoundError
    if not is_folder:
        found = Discovery([target] if os.path.lexists(target) else [])
    elif same_path(Path(os.path.realpath(target)), target):
        settings = get_integrity_settings()
        found = discover(
            target,
            settings.include_patterns,
            settings.exclude_patterns,
            lambda path: path_key(path) in own_files,
        )
    else:
        # A recorded folder that is now a link: only its recorded files count.
        found = Discovery()
    has_children = any(key != path_key(target) for key in recorded)
    _report_twins(found, recorded)
    return _Scope(
        target,
        is_folder or has_children,
        recorded,
        found,
        path_key(target) in own_files,
    )


def _locate(raw: Path, files: list[BaselineFile]) -> Path:
    literal = literal_target(raw)
    # Recorded paths have no links. If one matches the path as written, any link in
    # it appeared later, and following it would hide the replacement.
    if literal and any(is_within(Path(file.path), literal) for file in files):
        return literal
    return resolve_target(raw)


def _report_twins(found: Discovery, recorded: dict[str, BaselineFile]) -> None:
    """Report names that only differ in case, which a Windows folder can allow.

    Both have the same key, so one would hide the other.
    """
    known = {key: file.path for key, file in recorded.items()}
    for path in found.files:
        # As text, because two `WindowsPath` that differ in case are equal.
        name = str(path)
        other = known.setdefault(path_key(path), name)
        if other != name and os.path.lexists(other) and not _is_same(other, name):
            found.unreadable.append((path, "Another name differs only in case"))


def _is_same(first: str, second: str) -> bool:
    try:
        return os.path.samestat(os.lstat(first), os.lstat(second))
    except OSError:
        return False


def _own_files() -> set[str]:
    app = get_log_settings()
    database = get_database_settings().path
    log = app.directory / app.filename
    files = [get_integrity_settings().key_path, database, log]
    files += [database.with_name(database.name + end) for end in SIDE_FILE_SUFFIXES]
    files += [
        log.with_name(f"{log.name}.{number}")
        for number in range(1, app.backup_count + 1)
    ]
    # Only the folder is resolved: a link in place of a file must not exempt another.
    return {
        path_key(os.path.join(os.path.realpath(file.parent), file.name))
        for file in files
    }


def _hash(scope: _Scope) -> _Hashes:
    hashes = _Hashes({}, [], [])
    for path in scope.paths:
        try:
            hashes.done[path] = hash_file(path)
        except (
            FileNotFoundError,
            NotADirectoryError,
            SymbolicLinkError,
            NotRegularFileError,
        ) as error:
            if path_key(path) in scope.recorded:
                # The recorded file is not there any more.
                hashes.gone.append(path)
            else:
                hashes.unreadable.append(_unreadable(path, failure_reason(error)))
        except OSError as error:
            hashes.unreadable.append(_unreadable(path, failure_reason(error)))
    return hashes


def _save(
    session: Session, baseline: _Baseline, scope: _Scope, hashes: _Hashes
) -> SaveReport:
    """Store the hashes and forget what is gone. The unreadable keeps its row."""
    removed = [scope.recorded[path_key(path)] for path in hashes.gone]
    revision = None
    if hashes.done or removed:
        files = {path_key(file.path): file for file in baseline.files}
        for file in removed:
            del files[path_key(file.path)]
        baseline_repository.delete_files(session, removed)
        now = utcnow()
        for path, result in hashes.done.items():
            file = files.get(path_key(path)) or BaselineFile(path=str(path))
            file.sha256 = result.sha256
            file.size_bytes = result.size_bytes
            file.recorded_at = now
            files[path_key(path)] = file
            baseline_repository.add_file(session, file)
        revision = baseline.revision + 1
        baseline_repository.save_seal(
            session, revision, compute_seal(baseline.key, revision, files.values())
        )
    return SaveReport(
        scope.target,
        scope.is_directory,
        len(hashes.done),
        len(removed),
        [*hashes.unreadable, *_unreadable_folders(scope.found)],
        revision,
    )


def _log_saved(operation: str, report: SaveReport) -> SaveReport:
    """Called after the commit, so the log never names a revision that was not saved."""
    for item in report.unreadable:
        logger.warning(
            "Not recorded: path=%s reason=%s", display_path(item.path), item.detail
        )
    logger.info(
        "%s: operation=%s target=%s recorded=%d removed=%d unreadable=%d revision=%s",
        "Saved" if report.revision else "Nothing saved",
        operation,
        display_path(report.target),
        report.saved,
        report.removed,
        len(report.unreadable),
        report.revision or "-",
    )
    return report


def _compare(path: Path, recorded: BaselineFile | None) -> FileResult:
    if recorded is None:
        return FileResult(path, FileStatus.NEW, "Not in the baseline")
    try:
        current = hash_file(path, limit=recorded.size_bytes)
    except (FileNotFoundError, NotADirectoryError):
        return FileResult(path, FileStatus.MISSING)
    except SymbolicLinkError:
        return FileResult(path, FileStatus.MODIFIED, "Replaced by a symbolic link")
    except NotRegularFileError:
        return FileResult(path, FileStatus.MODIFIED, "No longer a regular file")
    except OSError as error:
        return _unreadable(path, failure_reason(error))
    if current.sha256 != recorded.sha256:
        return FileResult(path, FileStatus.MODIFIED, "Hash mismatch")
    if current.has_more:
        return FileResult(path, FileStatus.MODIFIED, "Content appended")
    return FileResult(path, FileStatus.UNMODIFIED)


def _unreadable(path: Path, reason: str) -> FileResult:
    return FileResult(path, FileStatus.UNREADABLE, reason)


def _unreadable_folders(found: Discovery) -> list[FileResult]:
    return [_unreadable(path, reason) for path, reason in found.unreadable]
