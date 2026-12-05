"""Tests for briefcast/logging_config.py."""

import logging
from collections.abc import Iterator

import pytest
from rich.console import Console

from briefcast.logging_config import console, setup_logging


@pytest.fixture(autouse=True)
def reset_logging() -> Iterator[None]:
    yield
    root = logging.getLogger()
    root.handlers.clear()
    logging.getLogger("briefcast").setLevel(logging.NOTSET)


def test_setup_logging_sets_info_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    setup_logging()
    assert logging.getLogger("briefcast").level == logging.INFO


def test_setup_logging_reads_log_level_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    setup_logging()
    assert logging.getLogger("briefcast").level == logging.DEBUG


def test_setup_logging_warning_level(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    setup_logging()
    assert logging.getLogger("briefcast").level == logging.WARNING


def test_setup_logging_falls_back_to_info_for_invalid_level(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "BANANA")
    setup_logging()
    assert logging.getLogger("briefcast").level == logging.INFO


def test_setup_logging_is_case_insensitive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "debug")
    setup_logging()
    assert logging.getLogger("briefcast").level == logging.DEBUG


def test_root_logger_set_to_warning_to_suppress_third_party(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    setup_logging()
    assert logging.getLogger().level == logging.WARNING


def test_console_is_importable() -> None:
    assert isinstance(console, Console)
