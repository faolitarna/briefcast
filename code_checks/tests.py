"""Runs pytest and checks that every required test ran."""

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from code_checks.commands import Result, run_command
from code_checks.settings import Settings

# Tells code_checks.pytest_recorder where to save its report. The name is here because this module must also
# load when pytest is not installed.
REPORT_VARIABLE = "CODE_CHECKS_TEST_REPORT"

# Exit codes of pytest: https://docs.pytest.org/en/stable/reference/exit-codes.html
_PASSED = 0
_TESTS_FAILED = 1


@dataclass(frozen=True)
class _TestReport:
    """The report of code_checks.pytest_recorder. The keys are pytest test IDs and the values are reasons."""

    ran: list[str]
    skipped: dict[str, str]
    not_loaded: dict[str, str]


def _is_in(test_id: str, path: str) -> bool:
    """Tell if a test is the one that the path names, or is in that file or folder."""
    path = path.rstrip("/")
    return test_id == path or test_id.startswith((f"{path}/", f"{path}::", f"{path}["))


def _find_groups_without_tests(report: _TestReport, settings: Settings) -> list[str]:
    return [
        f"Required group {group}: no test ran in {path}"
        for group, paths in settings.required_test_groups.items()
        for path in paths
        if not any(_is_in(test_id, path) for test_id in report.ran)
    ]


def _add_findings(result: Result, report: _TestReport, settings: Settings) -> None:
    result.incomplete += [f"Tests did not load: {path} ({reason})" for path, reason in report.not_loaded.items()]
    for test_id, reason in report.skipped.items():
        if any(_is_in(test_id, path) for path in settings.optional_tests):
            result.notes.append(f"Optional test skipped: {test_id} ({reason})")
        else:
            result.incomplete.append(f"Required test skipped: {test_id} ({reason})")
    # When a file does not load, pytest runs no tests at all, so these findings would only repeat that.
    if not report.not_loaded:
        if not report.ran:
            result.incomplete.append("No test ran.")
        result.incomplete += _find_groups_without_tests(report, settings)


def check_tests(settings: Settings) -> Result:
    with tempfile.TemporaryDirectory() as folder:
        report_file = Path(folder) / "report.json"
        # PYTHONPATH lets pytest import the recorder from the root of the repo.
        env = os.environ | {REPORT_VARIABLE: str(report_file), "PYTHONPATH": str(Path.cwd())}
        run = run_command("pytest", "-q", "-p", "code_checks.pytest_recorder", env=env)
        saved_report = report_file.read_text(encoding="utf-8") if report_file.exists() else ""

    result = Result("tests", run.output)
    if saved_report:
        _add_findings(result, _TestReport(**json.loads(saved_report)), settings)
    if run.code == _TESTS_FAILED:
        result.failed.append("pytest found failed tests.")
    elif run.code != _PASSED and not result.incomplete:
        result.incomplete.append(run.problem or f"pytest stopped with exit code {run.code}.")
    return result
