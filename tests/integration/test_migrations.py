"""The migrations match the models and can be undone."""

import sqlite3
from contextlib import closing

from alembic import command
from src.config.migrations import alembic_config, is_up_to_date
from tests.conftest import Tool


def _tables(tool: Tool) -> set[str]:
    with closing(sqlite3.connect(tool.database)) as connection:
        rows = connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        return {name for (name,) in rows}


def test_migrations_are_reversible_and_match_the_models(tool: Tool) -> None:
    tool.run("init", tool.write("syslog"))
    config = alembic_config()

    command.downgrade(config, "base")
    assert _tables(tool) == {"alembic_version"}
    assert not is_up_to_date()
    command.upgrade(config, "head")
    assert _tables(tool) == {"alembic_version", "baseline_files", "baseline_seal"}
    assert is_up_to_date()
    command.check(config)


def test_only_init_changes_the_tables(tool: Tool) -> None:
    log = tool.write("syslog")
    tool.run("init", log)
    command.downgrade(alembic_config(), "base")

    for name in ("check", "update"):
        result = tool.run(name, log)
        assert (result.code, result.out) == (2, "")
        assert "Error: " in result.err
    assert _tables(tool) == {"alembic_version"}
