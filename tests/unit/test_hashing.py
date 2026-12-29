"""SHA-256 of files, and of the part that was already recorded."""

import hashlib
from pathlib import Path

import pytest

from src.utils.hashing import hash_file


@pytest.fixture
def file(tmp_path: Path) -> Path:
    return tmp_path.resolve() / "app.log"


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b"", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
        (b"abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
        (
            b"a" * 1_000_000,
            "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0",
        ),
    ],
    ids=["empty", "abc", "million"],
)
def test_published_vectors(file: Path, content: bytes, expected: str) -> None:
    file.write_bytes(content)

    result = hash_file(file)

    assert (result.sha256, result.size_bytes) == (expected, len(content))
    assert not result.has_more


@pytest.mark.parametrize("size", [0, 1, 65_536, 1_048_576, 1_048_577, 3_000_000])
def test_only_the_recorded_part_of_a_longer_file_is_read(file: Path, size: int) -> None:
    content = bytes(range(256)) * 12_000
    file.write_bytes(content)

    result = hash_file(file, limit=size)

    assert result.sha256 == hashlib.sha256(content[:size]).hexdigest()
    assert (result.size_bytes, result.has_more) == (size, True)


@pytest.mark.parametrize("limit", [3, 4])
def test_a_file_that_is_not_longer(file: Path, limit: int) -> None:
    file.write_bytes(b"abc")

    result = hash_file(file, limit=limit)

    assert result == hash_file(file)


def test_line_endings_are_not_translated(file: Path) -> None:
    content = b"one\r\ntwo\x1athree\n"
    file.write_bytes(content)

    assert hash_file(file).sha256 == hashlib.sha256(content).hexdigest()


def test_only_regular_files_are_read(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        hash_file(tmp_path.resolve())
