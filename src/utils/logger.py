from __future__ import annotations

import copy
import logging
import sys
from io import TextIOWrapper
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TYPE_CHECKING

import coloredlogs

from src.utils.errors import failure_reason
from src.utils.permissions import create_private_directory
from src.utils.run_context import run_id_context

if TYPE_CHECKING:
    from src.config.settings import LogSettings

_CONSOLE_HANDLER_NAME = "integrity-check-console"
_FILE_HANDLER_NAME = "integrity-check-file"
_FORMAT = "%(asctime)s | %(name)s | %(levelname)s | %(run_id)s | %(message)s"
_APPLICATION_LOGGER_PREFIX = "src."


class RunContextFilter(logging.Filter):
    """Tag records with the run id; drop those of other libraries."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not record.name.startswith(_APPLICATION_LOGGER_PREFIX):
            return False
        record.run_id = run_id_context.get()
        return True


class NoTracebackFilter(logging.Filter):
    """Tracebacks only go to the log file."""

    def filter(self, record: logging.LogRecord) -> bool | logging.LogRecord:
        if record.exc_info is None:
            return True
        clean = copy.copy(record)
        clean.exc_info = clean.exc_text = None
        return clean


class PrivateRotatingFileHandler(RotatingFileHandler):
    """Log file in a private folder, created with the first record.

    When it cannot be written, it says so once and the tool continues.
    """

    _failed = False

    def _open(self) -> TextIOWrapper:
        create_private_directory(Path(self.baseFilename).parent)
        return super()._open()

    def handleError(self, record: logging.LogRecord) -> None:
        if self._failed:
            return
        self._failed = True
        error = sys.exc_info()[1]
        reason = type(error).__name__
        if isinstance(error, OSError):
            reason = failure_reason(error)
        logging.getLogger(__name__).error("The log file cannot be written: %s", reason)


def _find_handler(root_logger: logging.Logger, name: str) -> logging.Handler | None:
    return next(
        (
            candidate
            for candidate in root_logger.handlers
            if candidate.get_name() == name
        ),
        None,
    )


def _configure_handler(
    handler: logging.Handler,
    level: str,
    formatter: logging.Formatter,
) -> None:
    handler.setLevel(level)
    handler.setFormatter(formatter)
    if not any(isinstance(item, RunContextFilter) for item in handler.filters):
        handler.addFilter(RunContextFilter())


def setup_logger(name: str, settings: LogSettings) -> logging.Logger:
    root_logger = logging.getLogger()
    file_formatter = logging.Formatter(_FORMAT)
    # The output of a scheduled check is saved to a file, where colors are noise.
    console_formatter = (
        coloredlogs.ColoredFormatter(_FORMAT) if sys.stderr.isatty() else file_formatter
    )

    console_handler = _find_handler(root_logger, _CONSOLE_HANDLER_NAME)
    if console_handler is None:
        console_handler = logging.StreamHandler()
        console_handler.set_name(_CONSOLE_HANDLER_NAME)
        console_handler.addFilter(NoTracebackFilter())
        root_logger.addHandler(console_handler)
    _configure_handler(console_handler, settings.console_level.value, console_formatter)

    file_handler = _find_handler(root_logger, _FILE_HANDLER_NAME)
    if file_handler is None:
        file_handler = PrivateRotatingFileHandler(
            settings.directory / settings.filename,
            maxBytes=settings.max_bytes,
            backupCount=settings.backup_count,
            encoding="utf-8",
            errors="backslashreplace",
            delay=True,
        )
        file_handler.set_name(_FILE_HANDLER_NAME)
        root_logger.addHandler(file_handler)
    _configure_handler(file_handler, settings.level.value, file_formatter)

    logger = logging.getLogger(name)
    # Each handler applies its own level.
    logger.setLevel(min(console_handler.level, file_handler.level))
    logger.propagate = True
    return logger
