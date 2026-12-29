"""Entry point of both launchers, which choose the Python that runs it.

It must stay readable for old versions of Python, so that they can explain the problem.
"""

import sys


def _fail(reason: str) -> None:
    # 1 would mean that a file was modified.
    print("Error: " + reason, file=sys.stderr)
    sys.exit(2)


def _run() -> int:
    from src.config.settings import validate_runtime_settings
    from src.utils.errors import InvalidConfigurationError

    try:
        # Before importing the rest, whose loggers already need the settings.
        validate_runtime_settings()
    except InvalidConfigurationError as error:
        _fail(error.client_message)
    from src.cli import main

    return main()


if __name__ == "__main__":
    if sys.version_info < (3, 12):  # noqa: UP036
        _fail(
            "Python 3.12 or later is required, and this is "
            + sys.version.split()[0]
            + ". See the installation in README.md"
        )
    try:
        code = _run()
    except ImportError as error:
        _fail(str(error) + ". See the installation in README.md")
    sys.exit(code)
