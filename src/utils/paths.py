"""Comparison and safe display of paths."""

import os
import re
import sys
from itertools import dropwhile
from pathlib import Path


def resolve_target(raw: Path) -> Path:
    """Absolute path without links, except the last part when it is a file link."""
    raw = _simplify(raw)
    if os.path.islink(raw) and not os.path.isdir(raw):
        return Path(os.path.realpath(raw.parent)) / raw.name
    return Path(os.path.realpath(raw))


def literal_target(raw: Path) -> Path | None:
    """Absolute path as written, without following any link.

    None when `..` comes after a folder: if that folder is a link, only the system
    knows where it leads.
    """
    if ".." in dropwhile(lambda part: part == "..", raw.parts):
        return None
    return Path(os.path.abspath(_simplify(raw)))


def _simplify(raw: Path) -> Path:
    """Remove the prefixes that give one path two spellings."""
    if sys.platform == "win32":
        return Path(re.sub(r"^\\\\\?\\(?=[A-Za-z]:)", "", str(raw)))
    return Path(re.sub(r"^//", "/", str(raw)))


def path_key(path: str | Path) -> str:
    """Value that is equal for two spellings of the same path (case on Windows)."""
    return os.path.normcase(path)


def same_path(first: Path, second: Path) -> bool:
    return path_key(first) == path_key(second)


def is_within(path: Path, directory: Path) -> bool:
    """Whether the path is the directory itself or is under it."""
    prefix = path_key(directory).rstrip(os.sep) + os.sep
    return same_path(path, directory) or path_key(path).startswith(prefix)


def display_path(path: Path) -> str:
    """Path that cannot forge a line or send commands to the terminal."""
    return escape(str(path))


def escape(text: str) -> str:
    return "".join(
        character
        if character.isprintable()
        else character.encode("unicode_escape").decode("ascii")
        for character in text
    )
