"""Runs pytest and checks that every required test ran."""

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from code_checks.commands import Result, run_command
from code_checks.settings import Settings

# Tells code_checks.pytest_recorder where to save its report. The name is here because this module must also
# load when pytest is not installed.
REPORT_VARIABLE = "CODE_CHECKS_TEST_REPORT"


@dataclass
class TestReport:
    """What happened to each test. The lists hold pytest test IDs, and the dicts give a reason for each ID."""

    collected: list[str] = field(default_factory=list)
    ran: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)
    expected_failures: dict[str, str] = field(default_factory=dict)
    not_started: dict[str, str] = field(default_factory=dict)
    not_loaded: dict[str, str] = field(default_factory=dict)


def _is_in(test_id: str, path: str) -> bool:
    """Tell if a test is the one that the path names, or is in that file or folder."""
    path = path.rstrip("/")
    return test_id == path or test_id.startswith((f"{path}/", f"{path}::", f"{path}["))


def _find_groups_without_tests(tests_that_ran: set[str], settings: Settings) -> list[str]:
    return [
        f"Required group {group}: no test ran in {path}"
        for group, paths in settings.required_test_groups.items()
        for path in paths
        if not any(_is_in(test_id, path) for test_id in tests_that_ran)
    ]


def _find_missing_tests(report: TestReport, settings: Settings) -> list[str]:
    """Find the tests and groups that did not run and gave no reason."""
    tests_that_ran = set(report.ran) - set(report.skipped)
    explained = tests_that_ran.union(report.skipped, report.not_started, report.expected_failures)
    missing = [f"Required test did not run: {test_id}" for test_id in report.collected if test_id not in explained]
    if not tests_that_ran:
        missing.append("No test ran.")
    return missing + _find_groups_without_tests(tests_that_ran, settings)


def _add_findings(result: Result, report: TestReport, settings: Settings) -> None:
    result.failed += report.failed
    result.incomplete += [f"Tests did not load: {path} ({reason})" for path, reason in report.not_loaded.items()]
    result.incomplete += [
        f"Required test did not start: {test_id} ({reason})" for test_id, reason in report.not_started.items()
    ]
    result.notes += [f"Expected failure: {test_id} ({reason})" for test_id, reason in report.expected_failures.items()]
    for test_id, reason in report.skipped.items():
        if any(_is_in(test_id, path) for path in settings.optional_tests):
            result.notes.append(f"Optional test skipped: {test_id} ({reason})")
        else:
            result.incomplete.append(f"Required test skipped: {test_id} ({reason})")
    # When a file does not load, pytest runs no tests at all, so these findings would only repeat that.
    if not report.not_loaded:
        result.incomplete += _find_missing_tests(report, settings)


def check_tests(settings: Settings) -> Result:
    with tempfile.TemporaryDirectory() as folder:
        report_file = Path(folder) / "report.json"
        # PYTHONPATH lets pytest import the recorder from the root of the repo.
        python_path = os.pathsep.join(filter(None, [str(Path.cwd()), os.environ.get("PYTHONPATH")]))
        env = os.environ | {REPORT_VARIABLE: str(report_file), "PYTHONPATH": python_path}
        run = run_command("pytest", "-q", "-p", "code_checks.pytest_recorder", env=env)
        saved_report = report_file.read_text(encoding="utf-8") if report_file.exists() else ""

    result = Result("tests", run.output)
    if not saved_report:
        # A test can end the whole pytest process with exit code 0, so the exit code alone proves nothing.
        result.incomplete.append(run.problem or f"pytest stopped without a test report (exit code {run.code}).")
        return result
    _add_findings(result, TestReport(**json.loads(saved_report)), settings)
    if run.code != 0 and not result.failed and not result.incomplete:
        result.incomplete.append(f"pytest stopped with exit code {run.code}.")
    return result
