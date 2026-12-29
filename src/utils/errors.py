"""Expected application failures.

`client_message` is safe to display; the optional internal message only reaches the
logs.
"""

import os


class ApplicationError(Exception):
    exit_code = 2
    client_message = "The command could not be completed"

    def __init__(self, internal_message: str | None = None) -> None:
        super().__init__(internal_message or self.client_message)


class InvalidConfigurationError(ApplicationError):
    """The message only names variables, never their values."""

    def __init__(self, reason: str) -> None:
        self.client_message = f"Invalid configuration: {reason}"
        super().__init__()


class ForeignDatabaseError(ApplicationError):
    client_message = (
        "INTEGRITY_DB_PATH is the database of another program; nothing was changed"
    )


class BaselineNotInitializedError(ApplicationError):
    client_message = "There is no baseline yet; create it with `init`"


class BaselineAlreadyExistsError(ApplicationError):
    client_message = (
        "The path is already recorded; accept its current content with `update` "
        "or `init --force`"
    )


class BaselineTamperedError(ApplicationError):
    exit_code = 3
    client_message = (
        "The baseline was altered or deleted, so its results cannot be trusted; "
        "investigate it before starting again with `init --reset`"
    )


class SealKeyError(ApplicationError):
    client_message = (
        "The key of the baseline is missing, damaged, or not private; "
        "restore it, or start again with `init --reset`"
    )


class NoLogFilesError(ApplicationError):
    client_message = "There are no log files in this path"


class TargetNotFoundError(ApplicationError):
    client_message = "The path does not exist, or cannot be accessed"


class BaselineStorageError(ApplicationError):
    client_message = (
        "The baseline cannot be read or saved: it may be damaged, in use by another "
        "run, without permission, or from another version of the tool"
    )


def failure_reason(error: OSError) -> str:
    """Reason without the path, which could contain control characters."""
    if error.errno:
        return os.strerror(error.errno)
    return str(error) or type(error).__name__
