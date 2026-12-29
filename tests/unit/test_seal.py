"""The seal covers every field, without ambiguity."""

import os
from datetime import datetime

import pytest

from src.models.baseline_models import BaselineFile
from src.utils.errors import SealKeyError
from src.utils.seal import compute_seal, create_key, load_key
from tests.conftest import Tool

KEY = b"k" * 32
DATE = datetime(2026, 1, 2, 3, 4, 5, 6)


def _row(
    path: str = "/var/log/a",
    sha256: str = "0" * 64,
    size: int = 1,
    recorded_at: datetime = DATE,
) -> BaselineFile:
    return BaselineFile(
        path=path, sha256=sha256, size_bytes=size, recorded_at=recorded_at
    )


def test_order_does_not_matter() -> None:
    rows = [_row("/a"), _row("/b"), _row("/é")]

    assert compute_seal(KEY, 1, rows) == compute_seal(KEY, 1, rows[::-1])


@pytest.mark.parametrize(
    "other",
    [
        [],
        [_row("/var/log/b")],
        [_row(sha256="1" * 64)],
        [_row(size=2)],
        [_row(recorded_at=DATE.replace(microsecond=7))],
        [_row(), _row("/var/log/b")],
    ],
    ids=["no rows", "path", "hash", "size", "date", "extra row"],
)
def test_every_field_counts(other: list[BaselineFile]) -> None:
    assert compute_seal(KEY, 1, other) != compute_seal(KEY, 1, [_row()])


def test_revision_and_key_count() -> None:
    seal = compute_seal(KEY, 1, [_row()])

    assert compute_seal(KEY, 2, [_row()]) != seal
    assert compute_seal(b"x" * 32, 1, [_row()]) != seal


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ([_row("/a", "bc")], [_row("/ab", "c")]),
        ([_row("/a", "b", 11)], [_row("/a", "b1", 1)]),
        ([_row("/a\n/b")], [_row("/a"), _row("/b")]),
    ],
    ids=["path and hash", "hash and size", "one or two rows"],
)
def test_content_cannot_move_between_fields(
    first: list[BaselineFile], second: list[BaselineFile]
) -> None:
    assert compute_seal(KEY, 1, first) != compute_seal(KEY, 1, second)


def test_a_key_is_random_and_never_overwritten(tool: Tool) -> None:
    create_key()
    key = load_key()

    assert len(key) == 32
    assert key != bytes(32)
    with pytest.raises((SealKeyError, FileExistsError)):
        create_key()
    assert load_key() == key


def test_a_missing_key_is_not_created_when_reading(tool: Tool) -> None:
    with pytest.raises(SealKeyError):
        load_key()
    assert not os.path.lexists(tool.key)
