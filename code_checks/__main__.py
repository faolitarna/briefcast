"""Runs all checks at the same time and reports every problem in one pass.

Failed: a test or a rule found a problem. Incomplete: a required check or test did not run.
Both block the commit. The exit code is 0 only if every required check passed.
"""

import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

from code_checks.commands import Result, run_command
from code_checks.pytest_check import check_tests
from code_checks.settings import Settings, SettingsError, read_settings

# The smallest copy that jscpd reports.
_MIN_COPIED_LINES = "5"
_MIN_COPIED_TOKENS = "50"


def _check_rules(name: str, command: list[str], violation_text: str = "") -> Result:
    """Run a tool that returns 1 for a violation and a higher code if it cannot run.

    violation_text: for a tool that also returns 1 if it cannot run, the text that only a violation prints.
    """
    run = run_command(*command)
    result = Result(name, run.output)
    if run.code == 1 and violation_text in run.output:
        result.failed.append(f"{command[0]} found problems.")
    elif run.code != 0:
        result.incomplete.append(run.explain())
    return result


def _check_imports() -> Result:
    result = _check_rules("imports", ["lint-imports", "--no-logo", "--no-cache"], violation_text=" broken.")
    # Import Linter looks for contracts in several files, so only its answer tells if the project has any.
    if result.output.strip() == "Could not read any configuration.":
        return Result("imports", "Does not apply: this project has no Import Linter contracts.")
    return result


def _report_duplication() -> Result:
    """Show copied code. This is advice, so it never blocks a commit."""
    limits = ["--min-lines", _MIN_COPIED_LINES, "--min-tokens", _MIN_COPIED_TOKENS]
    run = run_command("jscpd", *limits, "--format", "python", "--no-colors", "--no-tips", "--exit-code=1", ".")
    result = Result("duplication (advisory)", run.output)
    if run.code == 1:
        result.notes.append("jscpd found copied code. Its locations are above.")
    elif run.code != 0:
        result.notes.append(run.explain())
    return result


def _run_all_checks(settings: Settings) -> list[Result]:
    checks: list[Callable[[], Result]] = [
        partial(_check_rules, "format", ["ruff", "format", "--check", "."]),
        partial(_check_rules, "lint", ["ruff", "check", "."]),
        partial(_check_rules, "complexity", ["complexipy", "--failed"], violation_text="FAILED"),
        partial(_check_rules, "types", ["ty", "check"]),
        _check_imports,
        partial(check_tests, settings),
        _report_duplication,
    ]
    with ThreadPoolExecutor() as pool:
        return list(pool.map(lambda check: check(), checks))


def _print_report(results: list[Result]) -> None:
    for result in results:
        print(f"== {result.name}\n{result.output.rstrip()}")
    print("\n== summary")
    for result in results:
        for note in result.notes:
            print(note)
    for title, problems_of in (("Failed", lambda r: r.failed), ("Incomplete", lambda r: r.incomplete)):
        for result in results:
            if problems := problems_of(result):
                print("\n  - ".join([f"{title}: {result.name}", *problems]))


def main() -> int:
    try:
        settings = read_settings(Path("pyproject.toml"))
    except SettingsError as err:
        print(f"Incomplete: settings\n  - {err}")
        return 1
    results = _run_all_checks(settings)
    _print_report(results)
    if any(result.failed or result.incomplete for result in results):
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
