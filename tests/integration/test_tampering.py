"""Attacks on the baseline, the files, and the output."""

import base64
import os
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from contextlib import AbstractContextManager, closing
from pathlib import Path

import pytest

from src.services import integrity_service
from tests.conftest import Tool

Link = Callable[[Path, Path], None]
Deny = Callable[[Path], AbstractContextManager[None]]

ALTERATIONS = {
    "hash": "UPDATE baseline_files SET sha256 = '{0}' WHERE size_bytes = 4",
    "size": "UPDATE baseline_files SET size_bytes = 5 WHERE size_bytes = 4",
    "date": "UPDATE baseline_files SET recorded_at = '2001-01-01 00:00:00.000000'",
    "path": "UPDATE baseline_files SET path = x'41' WHERE size_bytes = 4",
    "deleted row": "DELETE FROM baseline_files WHERE size_bytes = 4",
    "every row deleted": "DELETE FROM baseline_files",
    "inserted row": "INSERT INTO baseline_files (path, sha256, size_bytes, recorded_at)"
    " SELECT x'41', sha256, size_bytes, recorded_at FROM baseline_files LIMIT 1",
    "revision": "UPDATE baseline_seal SET revision = revision + 1",
    "mac": "UPDATE baseline_seal SET mac = '{0}'",
    "size of another type": "UPDATE baseline_files SET size_bytes = 'x'",
    "date of another type": "UPDATE baseline_files SET recorded_at = 'x'",
    "path of another type": "UPDATE baseline_files SET path = 7 WHERE size_bytes = 4",
    "deleted seal": "DELETE FROM baseline_seal",
}
COMMANDS = pytest.mark.parametrize(
    "command", [["check"], ["update"], ["init"], ["init", "--force"]], ids=" ".join
)


@pytest.fixture
def log(tool: Tool) -> Path:
    path = tool.write("auth.log", b"four")
    tool.write("syslog", b"longer content")
    assert tool.run("init", tool.logs).code == 0
    return path


@COMMANDS
@pytest.mark.parametrize("alteration", ALTERATIONS)
def test_an_altered_baseline_stops_every_command(
    tool: Tool, log: Path, command: list[str], alteration: str
) -> None:
    tool.sql(ALTERATIONS[alteration].format("0" * 64))
    before = tool.snapshot()

    result = tool.run(*command, log)

    assert (result.code, result.out) == (3, "")
    assert "Error: " in result.err
    assert tool.snapshot() == before


@COMMANDS
def test_another_key_does_not_open_the_baseline(
    tool: Tool, log: Path, command: list[str]
) -> None:
    tool.key.write_bytes(bytes(32))
    before = tool.snapshot()

    result = tool.run(*command, log)

    assert (result.code, result.out) == (3, "")
    assert tool.snapshot() == before


@COMMANDS
def test_a_lost_key_is_never_replaced(
    tool: Tool, log: Path, command: list[str]
) -> None:
    tool.key.unlink()
    before = tool.snapshot()

    result = tool.run(*command, log)

    assert (result.code, result.out) == (2, "")
    assert not tool.key.exists()
    assert tool.snapshot() == before


def test_a_shortened_key_is_rejected(tool: Tool, log: Path) -> None:
    tool.key.write_bytes(b"")

    assert tool.run("check", log).code in (2, 3)


def test_each_change_increases_the_revision(tool: Tool, log: Path) -> None:
    def revision() -> int:
        with closing(sqlite3.connect(tool.database)) as connection:
            [value] = connection.execute(
                "SELECT revision FROM baseline_seal"
            ).fetchone()
        return int(value)

    first = revision()
    tool.run("check", log)
    assert revision() == first
    tool.run("update", log)
    assert revision() == first + 1


def test_a_locked_database_changes_nothing(tool: Tool, log: Path) -> None:
    tool.configure(INTEGRITY_DB_BUSY_TIMEOUT_SECONDS="1")
    log.write_bytes(b"changed")
    before = tool.snapshot()
    with closing(sqlite3.connect(tool.database, isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")
        result = tool.run("update", log)
        other.execute("ROLLBACK")

    assert (result.code, result.out) == (2, "")
    assert tool.snapshot() == before


# Files


def test_a_file_replaced_by_a_link_is_reported(
    tool: Tool, log: Path, link: Link
) -> None:
    # The same content: only the link gives it away.
    copy = tool.root / "copy.log"
    log.rename(copy)
    link(log, copy)

    result = tool.run("check", log)

    assert (result.code, result.out) == (
        1,
        "Status: Modified (Replaced by a symbolic link)\n",
    )


def test_a_file_replaced_by_a_link_to_a_folder_is_reported(
    tool: Tool, log: Path, link: Link
) -> None:
    outside = tool.root / "outside"
    outside.mkdir()
    log.unlink()
    link(log, outside)

    result = tool.run("check", tool.logs)

    assert result.code == 1
    assert f"{log}: Modified (Replaced by a symbolic link)" in result.out.splitlines()


def test_a_folder_replaced_by_a_link_is_reported(tool: Tool, link: Link) -> None:
    log = tool.write("sub/app.log")
    tool.run("init", tool.logs)
    log.parent.rename(tool.root / "elsewhere")
    link(log.parent, tool.root / "elsewhere")

    result = tool.run("check", tool.logs)

    assert result.code == 1
    assert f"{log}: Modified (Replaced by a symbolic link)" in result.out.splitlines()
    assert tool.run("check", log.parent).code != 0
    assert tool.run("check", log).code != 0


def test_a_folder_replaced_by_a_link_is_not_accepted(tool: Tool, link: Link) -> None:
    log = tool.write("sub/app.log")
    tool.run("init", tool.logs)
    [row] = tool.rows()
    log.parent.rename(tool.root / "elsewhere")
    (tool.root / "elsewhere" / "app.log").write_bytes(b"forged")
    link(log.parent, tool.root / "elsewhere")

    tool.run("update", tool.logs)

    assert tool.rows() in ([], [row])


def test_links_in_a_directory_are_not_followed(tool: Tool, link: Link) -> None:
    log = tool.write("syslog")
    outside = tool.root / "outside"
    outside.mkdir()
    (outside / "private.log").write_bytes(b"private")
    link(tool.logs / "linked", outside)

    assert tool.run("init", tool.logs).code == 0
    assert tool.recorded() == {log}


def test_an_unreadable_file_is_not_counted_as_unmodified(
    tool: Tool, log: Path, unreadable: Deny
) -> None:
    with unreadable(log):
        single = tool.run("check", log)
        directory = tool.run("check", tool.logs)

    assert single.code == 2
    assert single.out.startswith("Status: Unreadable (")
    assert directory.code == 2
    assert directory.out.startswith(f"{log}: Unreadable (")
    assert directory.out.endswith(
        "Checked 2 files: 1 unmodified, 0 modified, 0 missing, 0 new, 1 unreadable\n"
        "Status: Incomplete\n"
    )


def test_a_difference_matters_more_than_an_unreadable_file(
    tool: Tool, log: Path, unreadable: Deny
) -> None:
    tool.write("new.log")
    with unreadable(log):
        result = tool.run("check", tool.logs)

    assert result.code == 1
    assert result.out.endswith("Status: Modified\n")


@pytest.mark.parametrize("command", [["update"], ["init", "--force"]], ids=" ".join)
def test_an_unreadable_file_keeps_its_hash(
    tool: Tool, log: Path, unreadable: Deny, command: list[str]
) -> None:
    [row] = [row for row in tool.rows() if row[0] == os.fsencode(log)]
    with unreadable(log):
        result = tool.run(*command, tool.logs)

    assert result.code == 2
    assert f"Not recorded: {log} (" in result.err
    assert row in tool.rows()
    assert tool.run("check", tool.logs).code == 0


@pytest.mark.parametrize("command", [["update"], ["init", "--force"]], ids=" ".join)
def test_an_unreadable_folder_keeps_its_hashes(
    tool: Tool, unreadable: Deny, command: list[str]
) -> None:
    hidden = tool.write("sub/deep/app.log")
    visible = tool.write("syslog")
    tool.run("init", tool.logs)
    with unreadable(hidden.parents[1]):
        check = tool.run("check", tool.logs)
        save = tool.run(*command, tool.logs)

    assert check.code == 2
    assert f"{hidden.parents[1]}: Unreadable (" in check.out
    assert save.code == 2
    assert f"Not recorded: {hidden.parents[1]} (" in save.err
    assert tool.recorded() == {hidden, visible}


def test_init_saves_what_it_can_read_and_says_what_it_cannot(
    tool: Tool, unreadable: Deny
) -> None:
    closed, open_ = tool.write("closed.log"), tool.write("open.log")
    with unreadable(closed):
        result = tool.run("init", tool.logs)

    assert result.code == 2
    assert f"Not recorded: {closed} (" in result.err
    assert tool.recorded() == {open_}


def test_init_of_one_unreadable_file_does_not_claim_success(
    tool: Tool, unreadable: Deny
) -> None:
    log = tool.write("closed.log")
    with unreadable(log):
        result = tool.run("init", log)

    assert result.code == 2
    assert "successfully" not in result.out
    assert tool.rows() == []


def test_a_reset_that_reads_nothing_keeps_the_baseline(
    tool: Tool, log: Path, unreadable: Deny
) -> None:
    before = tool.snapshot()
    with unreadable(log):
        result = tool.run("init", "--reset", log)

    assert (result.code, result.out) == (2, "")
    assert tool.snapshot() == before


def test_the_files_of_the_tool_are_skipped(tool: Tool) -> None:
    log = tool.write("syslog")
    rotated = tool.own_log.with_name("app.log.1")
    rotated.parent.mkdir()
    rotated.write_bytes(b"old")

    # The root holds the logs, but also the database, the key, and the log of the tool.
    assert tool.run("init", tool.root).code == 0
    assert tool.recorded() == {log}
    assert tool.run("check", tool.root).code == 0


# Output


@pytest.mark.parametrize(
    "name",
    ["a\nStatus: Unmodified", "a\x1b[2J.log", "a\u202egol.txt", "a\udc80.log"],
    ids=ascii,
)
def test_a_name_cannot_forge_the_output(tool: Tool, name: str) -> None:
    tool.run("init", tool.write("syslog"))
    try:
        tool.write(name)
    except OSError:
        pytest.skip("this system does not allow the name")

    result = tool.run("check", tool.logs)

    assert result.code == 1
    assert len(result.out.splitlines()) == 3
    assert all(line.isprintable() for line in result.out.splitlines())
    own_log = tool.own_log.read_text(encoding="utf-8")
    assert name not in own_log
    assert all(line.isprintable() for line in own_log.splitlines())
    assert tool.run("update", tool.logs).code == 0
    assert tool.run("check", tool.logs).code == 0


def test_the_key_is_never_shown(tool: Tool) -> None:
    tool.configure(INTEGRITY_LOG_LEVEL="DEBUG", INTEGRITY_LOG_CONSOLE_LEVEL="DEBUG")
    log = tool.write("syslog")
    results = [tool.run(command, log) for command in ("init", "check", "update")]
    key = tool.key.read_bytes()
    tool.key.write_bytes(bytes(32))
    results.append(tool.run("check", log))

    shown = "".join(result.out + result.err for result in results)
    shown += tool.own_log.read_text(encoding="utf-8")
    assert "syslog" in shown
    for secret in (key.hex(), base64.b64encode(key).decode(), repr(key)[2:-1]):
        assert secret not in shown


def test_an_unexpected_error_only_goes_to_the_log(
    tool: Tool, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(target: Path) -> None:
        raise RuntimeError("internal detail")

    monkeypatch.setattr(integrity_service, "check", fail)

    result = tool.run("check", tool.write("syslog"))

    assert (result.code, result.out) == (2, "")
    assert "Error: " in result.err
    assert "Traceback" not in result.err
    assert "internal detail" not in result.err
    assert "internal detail" in tool.own_log.read_text(encoding="utf-8")


# Permissions


@pytest.mark.skipif(sys.platform != "win32", reason="Windows permissions")
def test_only_the_owner_can_access_the_state_on_windows(tool: Tool, log: Path) -> None:
    for path in (tool.key, tool.key.parent, tool.database.parent):
        rules = subprocess.run(["icacls", str(path)], capture_output=True).stdout
        # (I) marks permissions inherited from the parent folder.
        assert b"(I)" not in rules, path


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_only_the_owner_can_access_the_state(tool: Tool, log: Path) -> None:
    for path in (tool.key, tool.key.parent, tool.database, tool.database.parent):
        assert path.stat().st_mode & 0o077 == 0, path


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_a_key_that_others_can_read_is_rejected(tool: Tool, log: Path) -> None:
    tool.key.chmod(0o644)

    assert tool.run("check", log).code == 2


def test_a_pipe_does_not_block_the_tool(tool: Tool, log: Path) -> None:
    if sys.platform == "win32":
        pytest.skip("Windows has no named pipes in folders")
    log.unlink()
    os.mkfifo(log)

    assert tool.run("check", log).code != 0
