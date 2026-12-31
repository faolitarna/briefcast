"""A pytest plugin that saves what happened to each test, for code_checks.tests."""

import json
import os
from pathlib import Path

import pytest

from code_checks.tests import REPORT_VARIABLE

_ran: list[str] = []
_skipped: dict[str, str] = {}
_not_loaded: dict[str, str] = {}


def _skip_reason(report: pytest.TestReport | pytest.CollectReport) -> str:
    if isinstance(report.longrepr, tuple):
        return str(report.longrepr[2]).removeprefix("Skipped: ")
    return str(getattr(report, "wasxfail", "") or "no reason given")


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    # pytest also marks an expected failure (xfail) as skipped, but that test ran.
    is_expected_failure = report.when == "call" and hasattr(report, "wasxfail")
    if report.skipped and not is_expected_failure:
        _skipped[report.nodeid] = _skip_reason(report)
    elif report.when == "call":
        _ran.append(report.nodeid)


def pytest_collectreport(report: pytest.CollectReport) -> None:
    if report.skipped:
        _skipped[report.nodeid] = _skip_reason(report)
    elif report.failed:
        # The last line names the cause, such as a missing module.
        _not_loaded[report.nodeid] = report.longreprtext.strip().splitlines()[-1].removeprefix("E").strip()


def pytest_sessionfinish() -> None:
    report = {"ran": _ran, "skipped": _skipped, "not_loaded": _not_loaded}
    Path(os.environ[REPORT_VARIABLE]).write_text(json.dumps(report), encoding="utf-8")
