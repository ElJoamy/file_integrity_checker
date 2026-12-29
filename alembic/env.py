"""Alembic environment. Uses the SQLite engine of the application."""

from logging.config import fileConfig

from sqlalchemy import Connection

from alembic import context
from src.config.database import get_engine
from src.models import baseline_models  # noqa: F401 - registers the tables
from src.models.base import Base

_CONFIG_FILE = context.config.config_file_name
if _CONFIG_FILE and context.config.attributes.get("configure_logging", True):
    fileConfig(_CONFIG_FILE, disable_existing_loggers=False)


def run_migrations_offline() -> None:
    context.configure(
        dialect_name="sqlite",
        target_metadata=Base.metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=True,
    )
    context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
elif "connection" in context.config.attributes:
    # `init` migrates inside its own transaction.
    run_migrations(context.config.attributes["connection"])
else:
    with get_engine().execution_options(immediate=True).begin() as own_connection:
        run_migrations(own_connection)
