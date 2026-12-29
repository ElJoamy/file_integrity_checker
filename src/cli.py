"""Command line: arguments, printed text, and exit codes.

integrity-check init [--force | --reset] <path>
integrity-check check <path>
integrity-check update <path>
"""

import argparse
import errno
import io
import logging
import os
import secrets
import sys
from pathlib import Path
from typing import NoReturn

from src.config.settings import get_log_settings
from src.schemas.reports import CheckReport, FileResult, FileStatus, SaveReport
from src.services import integrity_service
from src.utils.errors import ApplicationError, BaselineTamperedError
from src.utils.logger import setup_logger
from src.utils.paths import display_path, escape
from src.utils.run_context import run_id_context

logger = setup_logger(__name__, get_log_settings())

_COMMANDS = ("init", "check", "update")
_FAILURE = 2
_DIRECTORY_STATUS = {0: "Unmodified", 1: "Modified", 2: "Incomplete"}


def main(argv: list[str] | None = None) -> int:
    os.umask(0o077)
    for stream in (sys.stdout, sys.stderr):
        # A name that the console cannot show must not stop the report.
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="backslashreplace")
    options = _parse(sys.argv[1:] if argv is None else argv)
    run_id_context.set(secrets.token_hex(4))
    try:
        code = _run(options)
        sys.stdout.flush()
        return code
    except ApplicationError as error:
        level = logging.INFO
        if isinstance(error, BaselineTamperedError):
            level = logging.ERROR
        logger.log(level, "Stopped: error=%s reason=%s", type(error).__name__, error)
        return _fail(error.client_message, error.exit_code)
    except OSError as error:
        # The reader left, as in `| head`; Windows answers EINVAL instead of EPIPE.
        if error.errno not in (errno.EPIPE, errno.EINVAL):
            return _unexpected()
        # Python would complain again on exit.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return _FAILURE
    except KeyboardInterrupt:
        return _fail("Interrupted; nothing else was checked or saved")
    except Exception:
        return _unexpected()


def _unexpected() -> int:
    logger.exception("Unexpected error")
    return _fail("An unexpected error occurred; the log of the tool has the details")


def _fail(message: str, code: int = _FAILURE) -> int:
    print(f"Error: {message}", file=sys.stderr)
    return code


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # It quotes arguments, which can be file names, as in `check logs/*`.
        super().error(escape(message))


def _path(value: str) -> Path:
    if sys.platform == "win32":
        # Windows PowerShell passes 'C:\\my logs\\' with a quote at the end.
        value = value.rstrip('"')
    if not value:
        # `Path("")` is the current folder, which nobody asked for.
        raise argparse.ArgumentTypeError("the path is empty")
    return Path(value)


def _parse(arguments: list[str]) -> argparse.Namespace:
    # The assignment writes both `check` and `-check`.
    if arguments and arguments[0] in {
        f"{d}{c}" for d in ("-", "--") for c in _COMMANDS
    }:
        arguments = [arguments[0].lstrip("-"), *arguments[1:]]
    parser = _Parser(
        prog="integrity-check",
        description="Detects changes in log files with SHA-256 hashes.",
        epilog="Exit codes: 0 unmodified or saved, 1 differences found, "
        "2 not completed, 3 altered baseline.",
        allow_abbrev=False,
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    init = commands.add_parser(
        "init", help="record the hashes of a file or directory", allow_abbrev=False
    )
    mode = init.add_mutually_exclusive_group()
    mode.add_argument(
        "--force",
        action="store_true",
        help="record the path again and accept its current content",
    )
    mode.add_argument(
        "--reset",
        action="store_true",
        help="discard the whole baseline and start again with this path",
    )
    check = commands.add_parser(
        "check", help="compare with the recorded hashes", allow_abbrev=False
    )
    update = commands.add_parser(
        "update", help="accept the current content", allow_abbrev=False
    )
    for command in (init, check, update):
        command.add_argument("path", type=_path, help="log file or directory")
    return parser.parse_args(arguments)


def _run(options: argparse.Namespace) -> int:
    match options.command:
        case "init":
            saved = integrity_service.initialize(
                options.path, force=options.force, reset=options.reset
            )
            return _print_init(saved)
        case "update":
            return _print_update(integrity_service.update(options.path))
        case _:
            return _print_check(integrity_service.check(options.path))


def _print_init(report: SaveReport) -> int:
    if report.saved or report.removed:
        print("Hashes stored successfully.")
        if report.is_directory:
            print(f"Files recorded: {report.saved}")
    return _print_unreadable(report)


def _print_update(report: SaveReport) -> int:
    if report.saved or report.removed or not report.unreadable:
        if report.is_directory:
            print("Hashes updated successfully.")
            print(f"Files recorded: {report.saved}, removed: {report.removed}")
        elif report.saved:
            print("Hash updated successfully.")
        else:
            print("Hash removed: the file no longer exists.")
    return _print_unreadable(report)


def _print_unreadable(report: SaveReport) -> int:
    for result in report.unreadable:
        print(
            f"Not recorded: {display_path(result.path)} ({result.detail})",
            file=sys.stderr,
        )
    return report.exit_code


def _print_check(report: CheckReport) -> int:
    if not report.is_directory:
        print(f"Status: {_describe(report.results[0])}")
        return report.exit_code
    for result in report.results:
        if result.status is not FileStatus.UNMODIFIED:
            print(f"{display_path(result.path)}: {_describe(result)}")
    counts = ", ".join(
        f"{number} {status.lower()}" for status, number in report.counts().items()
    )
    print(f"Checked {len(report.results)} files: {counts}")
    print(f"Status: {_DIRECTORY_STATUS[report.exit_code]}")
    return report.exit_code


def _describe(result: FileResult) -> str:
    return f"{result.status} ({result.detail})" if result.detail else result.status
