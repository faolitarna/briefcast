"""Tests for briefcast/logging_config.py."""

import logging
from collections.abc import Iterator

import pytest

from briefcast.logging_config import setup_logging


@pytest.fixture(autouse=True)
def reset_logging() -> Iterator[None]:
    yield
    logging.getLogger().handlers.clear()
    logging.getLogger("briefcast").setLevel(logging.NOTSET)


@pytest.mark.parametrize("verbose", [False, True])
def test_other_packages_show_only_warnings(verbose: bool, capsys: pytest.CaptureFixture[str]) -> None:
    """Their details can contain request headers."""
    setup_logging(verbose=verbose)

    logging.getLogger("httpx").info("a detail")
    logging.getLogger("httpx").warning("a warning")

    output = capsys.readouterr().out
    assert "a detail" not in output
    assert "a warning" in output
