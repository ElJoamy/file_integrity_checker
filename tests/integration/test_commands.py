"""Every command, with the exact text and exit code of docs/PRD.md."""

import hashlib
import os
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.conftest import Tool

STORED = "Hashes stored successfully.\n"
RECORDED = b"one\ntwo\nthree\n"


def test_init_stores_the_hash_of_one_file(tool: Tool) -> None:
    log = tool.write("syslog", RECORDED)

    result = tool.run("init", log)

    assert (result.code, result.out) == (0, STORED)
    [(path, sha256, size, _)] = tool.rows()
    assert path == os.fsencode(log)
    assert (sha256, size) == (hashlib.sha256(RECORDED).hexdigest(), len(RECORDED))


def test_init_of_a_directory_includes_its_subdirectories(tool: Tool) -> None:
    files = {tool.write(name) for name in ("syslog", "nginx/access.log", "a/b/c/wtmp")}

    result = tool.run("init", tool.logs)

    assert (result.code, result.out) == (0, f"{STORED}Files recorded: 3\n")
    assert tool.recorded() == files


@pytest.mark.parametrize(
    ("content", "status", "code"),
    [
        pytest.param(RECORDED, "Unmodified", 0, id="same"),
        pytest.param(RECORDED + b"four\n", "Modified (Content appended)", 1, id="grow"),
        pytest.param(b"one\nTWO\nthree\n", "Modified (Hash mismatch)", 1, id="edit"),
        pytest.param(b"one\n", "Modified (Hash mismatch)", 1, id="truncate"),
        pytest.param(b"", "Modified (Hash mismatch)", 1, id="empty"),
        pytest.param(
            b"one\nTWO\nthree\nfour\n",
            "Modified (Hash mismatch)",
            1,
            id="edit-and-grow",
        ),
        pytest.param(None, "Missing", 1, id="deleted"),
    ],
)
def test_check_of_one_file(
    tool: Tool, content: bytes | None, status: str, code: int
) -> None:
    log = tool.write("auth.log", RECORDED)
    tool.run("init", log)
    before = tool.snapshot()
    if content is None:
        log.unlink()
    else:
        log.write_bytes(content)

    result = tool.run("check", log)

    assert (result.code, result.out) == (code, f"Status: {status}\n")
    assert tool.snapshot() == before


def test_an_edit_that_keeps_size_and_date_is_found(tool: Tool) -> None:
    log = tool.write("auth.log", RECORDED)
    tool.run("init", log)
    times = log.stat()
    log.write_bytes(RECORDED.replace(b"two", b"TWO"))
    os.utime(log, ns=(times.st_atime_ns, times.st_mtime_ns))

    assert tool.run("check", log).out == "Status: Modified (Hash mismatch)\n"


def test_check_of_a_file_that_was_never_recorded(tool: Tool) -> None:
    tool.run("init", tool.write("syslog"))

    result = tool.run("check", tool.write("new.log"))

    assert (result.code, result.out) == (1, "Status: New (Not in the baseline)\n")


def test_check_of_an_unchanged_directory(tool: Tool) -> None:
    tool.write("syslog")
    tool.write("sub/app.log")
    tool.run("init", tool.logs)

    result = tool.run("check", tool.logs)

    assert (result.code, result.out) == (
        0,
        "Checked 2 files: 2 unmodified, 0 modified, 0 missing, 0 new, 0 unreadable\n"
        "Status: Unmodified\n",
    )


def test_check_of_a_directory_lists_every_difference(tool: Tool) -> None:
    tool.write("same.log")
    edited, grown, deleted = (
        tool.write(name, RECORDED)
        for name in ("edited.log", "grown.log", "sub/old.log")
    )
    tool.run("init", tool.logs)
    edited.write_bytes(b"ONE\ntwo\nthree\n")
    grown.write_bytes(RECORDED + b"four\n")
    deleted.unlink()
    new = tool.write("sub/new.log")

    result = tool.run("check", tool.logs)

    *lines, summary, status = result.out.splitlines()
    assert result.code == 1
    assert sorted(lines) == sorted(
        [
            f"{edited}: Modified (Hash mismatch)",
            f"{grown}: Modified (Content appended)",
            f"{deleted}: Missing",
            f"{new}: New (Not in the baseline)",
        ]
    )
    assert summary == (
        "Checked 5 files: 1 unmodified, 2 modified, 1 missing, 1 new, 0 unreadable"
    )
    assert status == "Status: Modified"


def test_check_of_a_directory_that_vanished(tool: Tool) -> None:
    log = tool.write("nginx/access.log")
    tool.run("init", tool.logs)
    log.unlink()
    log.parent.rmdir()

    result = tool.run("check", log.parent)

    assert result.code == 1
    assert f"{log}: Missing" in result.out.splitlines()


def test_check_only_covers_the_given_path(tool: Tool) -> None:
    log = tool.write("nginx/access.log")
    # Shares the beginning of the name with the folder, but is outside it.
    sibling = tool.write("nginx-old/access.log")
    tool.run("init", tool.logs)
    sibling.write_bytes(b"changed")

    assert tool.run("check", log.parent).code == 0
    assert tool.run("check", log).code == 0


@pytest.mark.parametrize("prefix", ["-", "--"])
def test_commands_are_accepted_with_dashes(tool: Tool, prefix: str) -> None:
    log = tool.write("auth.log")

    assert tool.run(f"{prefix}init", log).out == STORED
    assert tool.run(f"{prefix}check", log).out == "Status: Unmodified\n"
    assert tool.run(f"{prefix}update", log).out == "Hash updated successfully.\n"


def test_update_accepts_the_current_content_of_a_file(tool: Tool) -> None:
    log = tool.write("syslog")
    other = tool.write("other.log")
    tool.run("init", tool.logs)
    log.write_bytes(b"changed")
    other.write_bytes(b"changed too")

    result = tool.run("update", log)

    assert (result.code, result.out) == (0, "Hash updated successfully.\n")
    assert tool.run("check", log).code == 0
    assert tool.run("check", other).code == 1


def test_update_adds_a_new_file(tool: Tool) -> None:
    tool.run("init", tool.write("syslog"))
    new = tool.write("new.log")

    result = tool.run("update", new)

    assert (result.code, result.out) == (0, "Hash updated successfully.\n")
    assert tool.run("check", new).code == 0


def test_update_forgets_a_deleted_file(tool: Tool) -> None:
    log = tool.write("syslog")
    kept = tool.write("kept.log")
    tool.run("init", tool.logs)
    log.unlink()

    result = tool.run("update", log)

    assert (result.code, result.out) == (
        0,
        "Hash removed: the file no longer exists.\n",
    )
    assert tool.recorded() == {kept}


def test_update_of_a_directory(tool: Tool) -> None:
    changed = tool.write("changed.log")
    deleted = tool.write("deleted.log")
    tool.write("same.log")
    tool.run("init", tool.logs)
    changed.write_bytes(b"changed")
    deleted.unlink()
    tool.write("new.log")

    result = tool.run("update", tool.logs)

    assert (result.code, result.out) == (
        0,
        "Hashes updated successfully.\nFiles recorded: 3, removed: 1\n",
    )
    assert tool.run("check", tool.logs).code == 0


@pytest.mark.parametrize("target", ["syslog", ".", "..", "sub"])
def test_a_second_init_is_refused(tool: Tool, target: str) -> None:
    log = tool.write("syslog")
    tool.write("sub/app.log")
    tool.run("init", tool.logs)
    before = tool.snapshot()
    log.write_bytes(b"tampered")

    result = tool.run("init", tool.logs / target)

    assert (result.code, result.out) == (2, "")
    assert "Error: " in result.err
    assert tool.snapshot() == before


def test_init_force_accepts_the_current_content(tool: Tool) -> None:
    changed = tool.write("changed.log")
    deleted = tool.write("deleted.log")
    tool.run("init", tool.logs)
    changed.write_bytes(b"changed")
    deleted.unlink()

    result = tool.run("init", "--force", tool.logs)

    assert (result.code, result.out) == (0, f"{STORED}Files recorded: 1\n")
    assert tool.recorded() == {changed}
    assert tool.run("check", tool.logs).code == 0


def test_init_adds_another_path_to_the_baseline(tool: Tool) -> None:
    first, second = tool.write("a/first.log"), tool.write("b/second.log")
    tool.run("init", first.parent)

    assert tool.run("init", second.parent).code == 0
    assert tool.recorded() == {first, second}
    assert tool.run("check", tool.logs).code == 0


def test_init_reset_starts_again_with_only_this_path(tool: Tool) -> None:
    first, second = tool.write("a/first.log"), tool.write("b/second.log")
    tool.run("init", first)

    result = tool.run("init", "--reset", second)

    assert (result.code, result.out) == (0, STORED)
    assert tool.recorded() == {second}


def _damage_file(tool: Tool) -> None:
    tool.database.write_bytes(b"this is not a database" * 500)


def _damage_seal(tool: Tool) -> None:
    tool.sql("DELETE FROM baseline_seal")


def _damage_key(tool: Tool) -> None:
    tool.key.unlink()


@pytest.mark.parametrize(
    ("damage", "code"), [(_damage_file, 2), (_damage_seal, 3), (_damage_key, 2)]
)
def test_only_init_reset_recovers_a_damaged_baseline(
    tool: Tool, damage: Callable[[Tool], None], code: int
) -> None:
    log = tool.write("syslog")
    tool.run("init", log)
    # Deleting or replacing an open file fails on Windows.
    tool.configure()
    damage(tool)

    assert tool.run("check", log).code == code
    assert tool.run("init", "--force", log).code == code
    assert tool.run("init", "--reset", log).code == 0
    assert tool.run("check", log).out == "Status: Unmodified\n"


@pytest.mark.parametrize("option", ["--force", "--reset"])
def test_a_failed_init_keeps_the_previous_baseline(tool: Tool, option: str) -> None:
    log = tool.write("syslog")
    tool.run("init", log)
    before = tool.snapshot()
    (tool.logs / "empty").mkdir()

    assert tool.run("init", option, tool.logs / "empty").code == 2
    assert tool.run("init", option, tool.logs / "nowhere").code == 2
    assert tool.snapshot() == before
    assert tool.run("check", log).code == 0


def test_a_failed_first_init_saves_nothing(tool: Tool) -> None:
    result = tool.run("init", tool.logs)

    assert (result.code, result.out) == (2, "")
    assert "Error: " in result.err
    assert tool.rows() == []
    assert tool.run("init", tool.write("syslog")).code == 0


@pytest.mark.parametrize("command", ["check", "update"])
def test_commands_need_a_baseline(tool: Tool, command: str) -> None:
    result = tool.run(command, tool.write("syslog"))

    assert (result.code, result.out) == (2, "")
    assert "Error: " in result.err
    assert not tool.database.exists()
    assert not tool.key.exists()


@pytest.mark.parametrize("command", ["init", "check", "update"])
def test_a_path_that_never_existed(tool: Tool, command: str) -> None:
    tool.run("init", tool.write("syslog"))

    result = tool.run(command, tool.logs / "nowhere.log")

    assert (result.code, result.out) == (2, "")
    assert "Error: " in result.err


@pytest.mark.parametrize(
    "arguments",
    [
        ["init"],
        ["verify", "syslog"],
        ["check", "--force", "syslog"],
        ["update", "--reset", "syslog"],
        ["check", "syslog", "auth.log"],
    ],
    ids=" ".join,
)
def test_wrong_usage(tool: Tool, arguments: list[str]) -> None:
    result = tool.run(*arguments)

    assert (result.code, result.out) == (2, "")
    assert "usage: " in result.err


def test_help_names_every_command(tool: Tool) -> None:
    result = tool.run("--help")

    assert result.code == 0
    assert all(command in result.out for command in ("init", "check", "update"))


@pytest.mark.parametrize("name", ["with spaces.log", "auditoría-日本-🔒.log", "-check"])
def test_unusual_names(tool: Tool, name: str) -> None:
    log = tool.write(f"my folder/{name}")

    assert tool.run("init", log).code == 0
    assert tool.run("check", log).code == 0
    log.write_bytes(b"changed")
    assert f"{log}: Modified" in tool.run("check", tool.logs).out


def test_a_relative_path_starts_at_the_current_folder(tool: Tool) -> None:
    log = tool.write("syslog")
    tool.monkeypatch.chdir(tool.logs)

    assert tool.run("init", "syslog").code == 0
    assert tool.recorded() == {log}
    assert tool.run("check", ".").code == 0
    assert tool.run("check", Path("..") / "logs" / "syslog").code == 0


@pytest.mark.skipif(os.path.normcase("A") == "A", reason="names distinguish case")
def test_the_case_of_a_windows_path_is_ignored(tool: Tool) -> None:
    log = tool.write("Syslog")
    tool.run("init", log)

    assert tool.run("check", str(log).upper()).out == "Status: Unmodified\n"
    assert tool.run("init", str(log).lower()).code == 2
    assert tool.run("update", str(log).upper()).code == 0
    assert len(tool.rows()) == 1


def test_an_empty_file(tool: Tool) -> None:
    log = tool.write("empty.log", b"")
    tool.run("init", log)

    assert tool.run("check", log).out == "Status: Unmodified\n"
    log.write_bytes(b"first\n")
    assert tool.run("check", log).out == "Status: Modified (Content appended)\n"


def test_patterns_narrow_a_directory(tool: Tool) -> None:
    kept = tool.write("sub/app.log")
    for name in ("app.txt", "debug.log", "sub/debug.log"):
        tool.write(name)
    tool.configure(
        INTEGRITY_INCLUDE_PATTERNS="*.log, *.audit",
        INTEGRITY_EXCLUDE_PATTERNS="debug*",
    )

    assert tool.run("init", tool.logs).code == 0
    assert tool.recorded() == {kept}
    assert tool.run("check", tool.logs).code == 0


def test_a_recorded_file_is_compared_even_if_excluded_later(tool: Tool) -> None:
    log = tool.write("debug.log")
    tool.write("app.log")
    tool.run("init", tool.logs)
    tool.configure(INTEGRITY_EXCLUDE_PATTERNS="debug*")
    log.write_bytes(b"tampered")

    result = tool.run("check", tool.logs)

    assert result.code == 1
    assert f"{log}: Modified (Hash mismatch)" in result.out.splitlines()
