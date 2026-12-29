"""The log of the tool: rotation, run id, and failures."""

import logging

from src.config.settings import get_log_settings
from src.utils.logger import setup_logger
from src.utils.run_context import run_id_context
from tests.conftest import Tool


def test_the_log_file_rotates(tool: Tool) -> None:
    tool.configure(INTEGRITY_LOG_MAX_BYTES="1024", INTEGRITY_LOG_BACKUP_COUNT="2")
    log = tool.write("syslog")
    for _ in range(20):
        tool.run("init", "--force", log)

    assert {path.name for path in tool.own_log.parent.iterdir()} == {
        "app.log",
        "app.log.1",
        "app.log.2",
    }


def test_each_line_has_the_id_of_its_run(tool: Tool) -> None:
    token = run_id_context.set("run-1234")
    try:
        logging.getLogger("src.example").warning("hello")
    finally:
        run_id_context.reset(token)

    [line] = tool.own_log.read_text(encoding="utf-8").splitlines()
    assert "run-1234" in line
    assert "hello" in line


def test_each_operation_is_logged(tool: Tool) -> None:
    log = tool.write("syslog")
    for command in ("init", "check", "update"):
        before = tool.own_log.read_text("utf-8") if tool.own_log.exists() else ""
        tool.run(command, log)
        added = tool.own_log.read_text("utf-8").removeprefix(before)
        assert "INFO" in added
        assert "syslog" in added


def test_an_unusable_log_folder_does_not_stop_the_tool(tool: Tool) -> None:
    blocker = tool.root / "blocker"
    blocker.write_bytes(b"a file, not a folder")
    tool.configure(INTEGRITY_LOG_DIRECTORY=blocker)
    log = tool.write("syslog")

    result = tool.run("init", log)

    assert (result.code, result.out) == (0, "Hashes stored successfully.\n")
    assert "Traceback" not in result.err
    assert result.err
    assert tool.run("check", log).code == 0


def _handlers() -> list[logging.Handler]:
    return [
        handler
        for handler in logging.getLogger().handlers
        if (handler.get_name() or "").startswith("integrity-check-")
    ]


def test_setup_logger_reuses_its_handlers(tool: Tool) -> None:
    before = _handlers()

    setup_logger("src.first", get_log_settings())
    setup_logger("src.second", get_log_settings())

    assert len(before) == 2
    assert _handlers() == before


def test_setup_logger_preserves_the_root_level(tool: Tool) -> None:
    level = logging.getLogger().level

    tool.configure(INTEGRITY_LOG_LEVEL="DEBUG")

    assert logging.getLogger().level == level


def test_records_of_other_libraries_are_dropped(tool: Tool) -> None:
    tool.run("init", tool.write("syslog"))

    logging.getLogger("alembic").error("noise of a library")

    assert "noise of a library" not in tool.own_log.read_text(encoding="utf-8")


def test_each_output_has_its_own_level(tool: Tool) -> None:
    tool.configure(INTEGRITY_LOG_LEVEL="ERROR", INTEGRITY_LOG_CONSOLE_LEVEL="INFO")

    result = tool.run("init", tool.write("syslog"))

    assert "Saved" in result.err
    assert not tool.own_log.exists()


def test_security_events_are_logged(tool: Tool) -> None:
    log = tool.write("syslog")
    tool.run("init", log)
    tool.run("init", "--reset", log)

    content = tool.own_log.read_text(encoding="utf-8")
    assert "src.config.migrations | INFO" in content
    assert "Database migrated: from=- to=" in content
    assert "Seal key created" in content
    assert "src.utils.seal | WARNING" in content
    assert "Seal key replaced" in content


def test_asking_for_help_creates_nothing(tool: Tool) -> None:
    tool.run("--help")

    assert not tool.own_log.parent.exists()
