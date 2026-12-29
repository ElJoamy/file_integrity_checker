"""Paths are shown safely and compared by whole folders."""

from pathlib import Path

import pytest

from src.utils.paths import display_path, is_within


@pytest.mark.parametrize(
    "name",
    ["a\nb", "a\rb", "a\tb", "a\x1b[31mb", "a\x07", "a\x9b31m", "a\u202eb", "a\udcffb"],
    ids=ascii,
)
def test_dangerous_characters_are_escaped(name: str) -> None:
    shown = display_path(Path(name))

    assert shown.isprintable()
    shown.encode("utf-8")
    assert shown != display_path(Path("ab"))


@pytest.mark.parametrize("name", ["with spaces.log", "auditoría-日本-🔒.log"])
def test_normal_names_do_not_change(name: str) -> None:
    assert display_path(Path("folder") / name) == str(Path("folder") / name)


def test_is_within_compares_whole_folder_names(tmp_path: Path) -> None:
    logs = tmp_path / "log"

    assert is_within(logs / "sub" / "syslog", logs)
    assert not is_within(tmp_path / "log-old" / "syslog", logs)
    assert not is_within(tmp_path, logs)
