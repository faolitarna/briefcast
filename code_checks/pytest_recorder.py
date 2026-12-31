"""A pytest plugin that saves what happened to each test, for code_checks.pytest_check."""

import json
import os
from pathlib import Path

import pytest

from code_checks.pytest_check import REPORT_VARIABLE, TestReport

_report = TestReport()


def _read_reason(report: pytest.TestReport | pytest.CollectReport) -> str:
    if hasattr(report, "wasxfail"):
        return str(report.wasxfail).removeprefix("reason: ") or "no reason given"
    if isinstance(report.longrepr, tuple):
        return str(report.longrepr[2]).removeprefix("Skipped: ")
    crash = getattr(report.longrepr, "reprcrash", None)
    # Without a crash record, the last line names the cause, such as a missing module.
    lines = str(crash.message if crash else report.longreprtext).strip().splitlines() or ["no reason given"]
    return lines[0] if crash else lines[-1].removeprefix("E").strip()


def pytest_collection_finish(session: pytest.Session) -> None:
    _report.collected += [item.nodeid for item in session.items]


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    if report.when == "call":
        _report.ran.append(report.nodeid)
    if hasattr(report, "wasxfail"):
        _report.expected_failures[report.nodeid] = _read_reason(report)
    elif report.skipped:
        _report.skipped[report.nodeid] = _read_reason(report)
    elif report.failed and report.when == "setup":
        _report.not_started[report.nodeid] = _read_reason(report)
    elif report.failed:
        _report.failed.append(report.nodeid)


def pytest_collectreport(report: pytest.CollectReport) -> None:
    if report.skipped:
        _report.skipped[report.nodeid] = _read_reason(report)
    elif report.failed:
        _report.not_loaded[report.nodeid] = _read_reason(report)


def pytest_sessionfinish() -> None:
    Path(os.environ[REPORT_VARIABLE]).write_text(json.dumps(vars(_report)), encoding="utf-8")
