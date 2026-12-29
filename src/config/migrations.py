"""Alembic, used from the code so that `init` prepares the database."""

from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from alembic import command
from src.config.database import describe, get_engine
from src.config.settings import PROJECT_ROOT, get_log_settings
from src.utils.errors import BaselineStorageError
from src.utils.logger import setup_logger
from src.utils.permissions import restrict_to_owner

logger = setup_logger(__name__, get_log_settings())


def alembic_config() -> Config:
    config = Config(PROJECT_ROOT / "alembic.ini")
    config.attributes["configure_logging"] = False
    return config


def upgrade_database(engine: Engine | None = None) -> None:
    """Apply the pending migrations, all or none."""
    engine = engine or get_engine()
    config = alembic_config()
    try:
        with engine.execution_options(immediate=True).begin() as connection:
            before = MigrationContext.configure(connection).get_current_revision()
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            after = MigrationContext.configure(connection).get_current_revision()
        restrict_to_owner(Path(str(engine.url.database)))
        if after != before:
            logger.info("Database migrated: from=%s to=%s", before or "-", after)
    except (SQLAlchemyError, CommandError, OSError) as error:
        raise BaselineStorageError(f"cannot migrate: {describe(error)}") from error


def is_up_to_date() -> bool:
    head = ScriptDirectory.from_config(alembic_config()).get_current_head()
    try:
        with get_engine().connect() as connection:
            current = MigrationContext.configure(connection).get_current_revision()
    except (SQLAlchemyError, CommandError) as error:
        raise BaselineStorageError(describe(error)) from error
    return current == head
