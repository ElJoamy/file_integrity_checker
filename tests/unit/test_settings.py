"""Settings are optional, validated, and documented."""

import re
from pathlib import Path

import pytest
from pydantic import ValidationError
from pydantic_settings import BaseSettings

from src.config import settings as settings_module
from src.config.settings import (
    PROJECT_ROOT,
    DatabaseSettings,
    IntegritySettings,
    get_database_settings,
)
from tests.conftest import Tool

SETTINGS = [
    value
    for value in vars(settings_module).values()
    if isinstance(value, type)
    and issubclass(value, BaseSettings)
    and value is not BaseSettings
    and value.model_fields
]
NAMES = {
    f"{settings.model_config['env_prefix']}{name}".upper()
    for settings in SETTINGS
    for name in settings.model_fields
}


@pytest.mark.parametrize("settings", SETTINGS, ids=lambda s: s.__name__)
def test_every_setting_is_described(settings: type[BaseSettings]) -> None:
    missing = [n for n, f in settings.model_fields.items() if not f.description]
    assert missing == []


def test_env_example_lists_exactly_the_real_settings() -> None:
    content = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
    assert set(re.findall(r"(?m)^([A-Z0-9_]+)=", content)) == NAMES


def test_readme_documents_every_setting() -> None:
    guide = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    assert [name for name in sorted(NAMES) if f"`{name}`" not in guide] == []


def test_defaults_belong_to_the_project(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)

    assert DatabaseSettings().path == PROJECT_ROOT / "data" / "integrity.db"
    assert (
        IntegritySettings().key_path == PROJECT_ROOT / "secrets" / "baseline_hmac.key"
    )


def test_relative_paths_do_not_depend_on_the_current_folder(tool: Tool) -> None:
    tool.monkeypatch.chdir(tool.logs)
    tool.configure(INTEGRITY_DB_PATH=Path("other") / "integrity.db")

    assert get_database_settings().path == PROJECT_ROOT / "other" / "integrity.db"


def test_the_home_folder_is_expanded(tool: Tool) -> None:
    tool.configure(INTEGRITY_DB_PATH="~/integrity.db")

    assert get_database_settings().path == Path.home() / "integrity.db"


@pytest.mark.parametrize(
    ("settings", "name", "value"),
    [
        (DatabaseSettings, "INTEGRITY_DB_BUSY_TIMEOUT_SECONDS", "0"),
        (DatabaseSettings, "INTEGRITY_DB_BUSY_TIMEOUT_SECONDS", "601"),
        (DatabaseSettings, "INTEGRITY_DB_PATH", " "),
        (IntegritySettings, "INTEGRITY_INCLUDE_PATTERNS", ""),
        (IntegritySettings, "INTEGRITY_INCLUDE_PATTERNS", " , "),
    ],
)
def test_wrong_values_are_rejected(
    monkeypatch: pytest.MonkeyPatch,
    settings: type[BaseSettings],
    name: str,
    value: str,
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        settings()
