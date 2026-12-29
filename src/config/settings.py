"""Typed configuration: one `BaseSettings` class and one cached getter per area.

Every variable starts with `INTEGRITY_`. The tool runs in terminals where other projects
may have left a `DB_PATH`, and it must never use their database.
"""

import os
from enum import StrEnum
from functools import cache
from pathlib import Path
from typing import Annotated

from dotenv import dotenv_values
from pydantic import BeforeValidator, Field, ValidationError
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from src.utils.errors import InvalidConfigurationError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
_PREFIX = "INTEGRITY_"
_ENV_FILE_VARIABLE = f"{_PREFIX}ENV_FILE"
_ENV_FILE = Path(os.environ.get(_ENV_FILE_VARIABLE) or PROJECT_ROOT / ".env")


def _split_csv(value: object) -> object:
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return value


def _from_project_root(value: object) -> object:
    if not isinstance(value, str | Path):
        return value
    if not str(value).strip():
        raise ValueError("the path is empty")
    return PROJECT_ROOT / Path(value).expanduser()


CsvList = Annotated[list[str], NoDecode, BeforeValidator(_split_csv)]
ProjectPath = Annotated[Path, BeforeValidator(_from_project_root)]


def _config(prefix: str) -> SettingsConfigDict:
    return SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        env_prefix=prefix,
        # The file also has the variables of the other classes, and
        # `validate_runtime_settings` rejects the unknown ones.
        extra="ignore",
        validate_default=True,
        hide_input_in_errors=True,
    )


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class LogSettings(BaseSettings):
    level: LogLevel = Field(
        default=LogLevel.INFO, description="Minimum severity written to the log file"
    )
    console_level: LogLevel = Field(
        default=LogLevel.ERROR,
        description="Minimum severity shown on the console (stderr)",
    )
    directory: ProjectPath = Field(
        default=Path("logs"),
        description="Directory of the rotating log files of the tool",
    )
    filename: str = Field(
        default="app.log",
        pattern=r"^[A-Za-z0-9._-]+\.log$",
        description="Filename of the rotating log of the tool",
    )
    max_bytes: int = Field(
        default=10_000_000,
        ge=1024,
        le=1_000_000_000,
        description="Maximum size in bytes of each log file of the tool",
    )
    backup_count: int = Field(
        default=5,
        ge=1,
        le=100,
        description="Number of rotated log files of the tool retained",
    )

    model_config = _config(f"{_PREFIX}LOG_")


class DatabaseSettings(BaseSettings):
    path: ProjectPath = Field(
        default=Path("data/integrity.db"),
        description="SQLite file that stores the baseline",
    )
    busy_timeout_seconds: int = Field(
        default=30,
        ge=1,
        le=600,
        description="Seconds to wait while another run is changing the baseline",
    )

    model_config = _config(f"{_PREFIX}DB_")


class IntegritySettings(BaseSettings):
    key_path: ProjectPath = Field(
        default=Path("secrets/baseline_hmac.key"),
        description="Secret key that seals the baseline; the first `init` creates it",
    )
    include_patterns: CsvList = Field(
        default_factory=lambda: ["*"],
        min_length=1,
        description="Comma-separated patterns of the file names a directory includes",
    )
    exclude_patterns: CsvList = Field(
        default_factory=list,
        description="Comma-separated patterns of the file names a directory skips",
    )

    model_config = _config(_PREFIX)


@cache
def get_log_settings() -> LogSettings:
    return LogSettings()


@cache
def get_database_settings() -> DatabaseSettings:
    return DatabaseSettings()


@cache
def get_integrity_settings() -> IntegritySettings:
    return IntegritySettings()


_CLASSES = (LogSettings, DatabaseSettings, IntegritySettings)
_PREFIXES = {item.__name__: str(item.model_config["env_prefix"]) for item in _CLASSES}


def _reject_unknown(names: set[str]) -> None:
    """A misspelled pattern would silently change which files are checked."""
    known = {
        f"{_PREFIXES[settings.__name__]}{name}".upper()
        for settings in _CLASSES
        for name in settings.model_fields
    }
    found = {name.upper() for name in names if name.upper().startswith(_PREFIX)}
    if unknown := sorted(found - known - {_ENV_FILE_VARIABLE}):
        raise InvalidConfigurationError(f"unknown variables: {', '.join(unknown)}")


def validate_runtime_settings() -> None:
    """Reject at startup what would otherwise be ignored or fail halfway."""
    if os.environ.get(_ENV_FILE_VARIABLE) and not _ENV_FILE.is_file():
        raise InvalidConfigurationError(f"the file of {_ENV_FILE_VARIABLE} is missing")
    try:
        names = {*os.environ, *dotenv_values(_ENV_FILE, encoding="utf-8")}
        _reject_unknown(names)
        for getter in (get_log_settings, get_database_settings, get_integrity_settings):
            getter()
    except UnicodeDecodeError as error:
        raise InvalidConfigurationError("the .env file is not UTF-8") from error
    except ValidationError as error:
        prefix = _PREFIXES[error.title]
        details = "; ".join(
            f"{prefix}{'.'.join(map(str, item['loc']))}".upper() + f": {item['msg']}"
            for item in error.errors(include_input=False, include_url=False)
        )
        raise InvalidConfigurationError(details) from error
