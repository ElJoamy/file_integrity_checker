"""SQLite engine and the transactions of the baseline."""

import os
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from functools import cache
from pathlib import Path

from sqlalchemy import URL, Connection, Engine, NullPool, create_engine, event
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.config.settings import get_database_settings
from src.models import baseline_models  # noqa: F401 - fills Base.metadata
from src.models.base import Base
from src.utils.errors import BaselineStorageError, ForeignDatabaseError
from src.utils.permissions import create_private_directory

SIDE_FILE_SUFFIXES = ("-journal", "-wal", "-shm")


def _create_engine(path: Path) -> Engine:
    settings = get_database_settings()
    try:
        create_private_directory(path.parent)
    except OSError as error:
        raise BaselineStorageError(f"cannot create the folder: {error!r}") from error
    engine = create_engine(
        URL.create("sqlite+pysqlite", database=str(path)),
        connect_args={
            "timeout": settings.busy_timeout_seconds,
            # The driver would delay BEGIN until the first write.
            "isolation_level": None,
        },
        # Windows cannot replace a file that an idle connection keeps open.
        poolclass=NullPool,
        # Keeps paths and hashes out of exception messages and logs.
        hide_parameters=True,
    )
    event.listen(engine, "begin", _begin)
    return engine


def _begin(connection: Connection) -> None:
    immediate = connection.get_execution_options().get("immediate", False)
    connection.exec_driver_sql("BEGIN IMMEDIATE" if immediate else "BEGIN")


@cache
def get_engine() -> Engine:
    return _create_engine(get_database_settings().path)


def database_exists() -> bool:
    """Ask before connecting, because SQLite creates a missing file."""
    try:
        get_database_settings().path.stat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError as error:
        raise BaselineStorageError(f"cannot access: {error!r}") from error
    return True


def require_own_database() -> None:
    """Refuse the database of another program, which `init` would alter or replace.

    A damaged file has no tables to protect, and `init --reset` must accept it.
    """
    path = get_database_settings().path
    if not database_exists():
        return
    try:
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as found:
            rows = found.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            tables = {name for (name,) in rows}
    except sqlite3.Error:
        return
    if tables - {*Base.metadata.tables, "alembic_version"}:
        raise ForeignDatabaseError


def close_database() -> None:
    if get_engine.cache_info().currsize:
        get_engine().dispose()
    get_engine.cache_clear()


@contextmanager
def read_session() -> Iterator[Session]:
    try:
        with Session(get_engine(), expire_on_commit=False) as session:
            yield session
    except SQLAlchemyError as error:
        raise BaselineStorageError(describe(error)) from error


@contextmanager
def write_session(engine: Engine | None = None) -> Iterator[Session]:
    """Hold the write lock from the first read until the commit."""
    bind = (engine or get_engine()).execution_options(immediate=True)
    try:
        with Session(bind, expire_on_commit=False) as session, session.begin():
            yield session
    except SQLAlchemyError as error:
        raise BaselineStorageError(describe(error)) from error


@contextmanager
def replacement_engine() -> Iterator[Engine]:
    """Engine of an empty database that replaces the current one on success."""
    path = get_database_settings().path
    temporary = path.with_name(f"{path.name}.{secrets.token_hex(4)}.new")
    engine = _create_engine(temporary)
    try:
        yield engine
        close_database()
        # SQLite would apply a leftover journal to the new file.
        for suffix in SIDE_FILE_SUFFIXES:
            path.with_name(path.name + suffix).unlink(missing_ok=True)
        os.replace(temporary, path)
    except OSError as error:
        raise BaselineStorageError(f"cannot replace: {error!r}") from error
    finally:
        temporary.unlink(missing_ok=True)


def describe(error: Exception) -> str:
    original = getattr(error, "orig", None)
    if isinstance(original, sqlite3.Error):
        return f"{type(original).__name__}: {original}"
    return type(error).__name__
