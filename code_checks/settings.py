"""The project's own settings for the checks, from pyproject.toml."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path


class SettingsError(Exception):
    """The settings in pyproject.toml are wrong."""


@dataclass(frozen=True)
class Settings:
    """Each test path is a folder, a file or a pytest test ID. A test is required unless it is optional."""

    required_test_groups: dict[str, list[str]] = field(default_factory=dict)
    optional_tests: list[str] = field(default_factory=list)


def _read_paths(name: str, value: object) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(path, str) and path for path in value):
        raise SettingsError(f"{name} must be a list of test paths")
    return [str(path) for path in value]


def _read_groups(value: object) -> dict[str, list[str]]:
    if not isinstance(value, dict):
        raise SettingsError("required-test-groups must be a table of groups")
    groups = {str(group): _read_paths(f"required-test-groups.{group}", paths) for group, paths in value.items()}
    # A group without paths would require nothing.
    if empty := [group for group, paths in groups.items() if not paths]:
        raise SettingsError(f"required-test-groups has groups without test paths: {', '.join(empty)}")
    return groups


def read_settings(pyproject: Path) -> Settings:
    try:
        tools = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool", {})
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as err:
        raise SettingsError(str(err)) from err
    # A wrong name must not turn a requirement off without a message.
    if "code_checks" in tools:
        raise SettingsError("the table name is [tool.code-checks], not [tool.code_checks]")
    table = tools.get("code-checks", {})
    if not isinstance(table, dict):
        raise SettingsError("[tool.code-checks] must be a table")
    settings = Settings(
        required_test_groups=_read_groups(table.pop("required-test-groups", {})),
        optional_tests=_read_paths("optional-tests", table.pop("optional-tests", [])),
    )
    if table:
        raise SettingsError(f"unknown settings in [tool.code-checks]: {', '.join(table)}")
    return settings
