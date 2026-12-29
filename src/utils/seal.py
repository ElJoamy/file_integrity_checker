"""HMAC seal of the baseline, and the key that it needs."""

import hashlib
import hmac
import operator
import os
import secrets
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

from src.config.settings import get_integrity_settings, get_log_settings
from src.models.baseline_models import BaselineFile
from src.utils.errors import SealKeyError, failure_reason
from src.utils.logger import setup_logger
from src.utils.permissions import (
    create_private_directory,
    is_private,
    restrict_to_owner,
)

logger = setup_logger(__name__, get_log_settings())

_KEY_BYTES = 32
_VERSION = b"file-integrity-checker:baseline:v1"


def key_exists() -> bool:
    return os.path.lexists(get_integrity_settings().key_path)


def load_key() -> bytes:
    try:
        with get_integrity_settings().key_path.open("rb") as file:
            if not is_private(os.fstat(file.fileno())):
                raise SealKeyError("another user owns the key or can access it")
            key = file.read(_KEY_BYTES + 1)
    except OSError as error:
        raise SealKeyError(f"cannot read the key: {failure_reason(error)}") from error
    if len(key) != _KEY_BYTES:
        raise SealKeyError("the key does not have the expected length")
    return key


def create_key() -> bytes:
    """Create the key file. It never overwrites an existing one."""
    key = _write_key(get_integrity_settings().key_path)
    logger.info("Seal key created")
    return key


def discard_key() -> None:
    """Undo `create_key` when the baseline could not be saved."""
    get_integrity_settings().key_path.unlink(missing_ok=True)
    logger.warning("Seal key discarded: the baseline was not saved")


@contextmanager
def replacement_key() -> Iterator[bytes]:
    """New key that takes the place of the current one only if the block succeeds."""
    path = get_integrity_settings().key_path
    temporary = path.with_name(f"{path.name}.{secrets.token_hex(4)}.new")
    key = _write_key(temporary)
    try:
        yield key
        try:
            os.replace(temporary, path)
        except OSError as error:
            reason = failure_reason(error)
            raise SealKeyError(f"cannot replace the key: {reason}") from error
        logger.warning("Seal key replaced")
    finally:
        temporary.unlink(missing_ok=True)


def _write_key(path: Path) -> bytes:
    key = secrets.token_bytes(_KEY_BYTES)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    try:
        create_private_directory(path.parent)
        descriptor = os.open(path, flags, 0o600)
        try:
            with open(descriptor, "wb") as file:
                # Before writing, so that nobody can read it in between.
                restrict_to_owner(path)
                file.write(key)
                file.flush()
                os.fsync(file.fileno())
        except BaseException:
            path.unlink(missing_ok=True)
            raise
    except OSError as error:
        raise SealKeyError(f"cannot create the key: {failure_reason(error)}") from error
    return key


def compute_seal(key: bytes, revision: int, rows: Iterable[BaselineFile]) -> str:
    seal = hmac.new(key, digestmod=hashlib.sha256)
    for value in _fields(revision, rows):
        # The length prevents moving content from one field to the next.
        seal.update(len(value).to_bytes(8, "big"))
        seal.update(value)
    return seal.hexdigest()


def verify_seal(
    key: bytes, revision: int, rows: Iterable[BaselineFile], mac: str
) -> bool:
    expected = compute_seal(key, revision, rows)
    return hmac.compare_digest(expected.encode(), mac.encode())


def _fields(revision: int, rows: Iterable[BaselineFile]) -> Iterator[bytes]:
    yield _VERSION
    yield _integer(revision)
    for row in sorted(rows, key=lambda row: os.fsencode(row.path)):
        yield os.fsencode(row.path)
        yield row.sha256.encode()
        yield _integer(row.size_bytes)
        yield row.recorded_at.isoformat().encode()


def _integer(value: int) -> bytes:
    # SQLite columns accept any type; `index` rejects what is not an integer.
    return str(operator.index(value)).encode()
