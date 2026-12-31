"""Tests for run-code-checks. Each test runs the script in a temporary Git project.

The project uses the tools of this repo's environment, so no test needs network access.
"""

import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

import pytest

_REPO = Path(__file__).parent.parent
_PYPROJECT = """
[project]
name = "sample"
version = "0"
requires-python = ">=3.14"

[tool.ruff]
line-length = 120

[tool.ruff.lint]
select = ["F", "C90"]

[tool.complexipy]
paths = ["."]
max-complexity-allowed = 10

[tool.pytest.ini_options]
testpaths = ["tests"]
"""
_PASSING_TEST = "def test_passes() -> None:\n    assert True\n"
_SKIPPED_TEST = """import pytest


@pytest.mark.skip(reason="needs Java 21")
def test_search() -> None:
    assert True
"""


class Project:
    """A small Git project that has its own copy of the script."""

    def __init__(self, root: Path) -> None:
        self.root = root
        shutil.copy(_REPO / "run-code-checks", root)
        if (_REPO / "code_checks").exists():
            shutil.copytree(_REPO / "code_checks", root / "code_checks", ignore=shutil.ignore_patterns("__pycache__"))
        # A git hook sets GIT_DIR and similar variables. They would point git at this repo.
        self.env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
        self.env |= {"UV_PROJECT_ENVIRONMENT": sys.prefix, "UV_NO_SYNC": "1", "UV_FROZEN": "1"}
        # S603 and S607: safe, because this fixed command only creates the test project.
        subprocess.run(["git", "init", "-q", root], env=self.env, check=True, timeout=30)  # noqa: S603, S607
        self.write("pyproject.toml", _PYPROJECT)
        self.write("sample/__init__.py", "")

    def write(self, path: str, text: str) -> None:
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    def configure(self, toml: str) -> None:
        self.write("pyproject.toml", f"{_PYPROJECT}\n{toml}")

    def run_checks(self) -> tuple[int, str]:
        run = subprocess.run(
            ["./run-code-checks"], cwd=self.root, env=self.env, capture_output=True, text=True, timeout=120
        )
        return run.returncode, run.stdout + run.stderr


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path)


def test_clean_project_passes(project: Project) -> None:
    project.write("tests/test_a.py", _PASSING_TEST)

    code, output = project.run_checks()

    assert code == 0, output
    assert "All checks passed." in output


def test_project_without_tests_is_incomplete(project: Project) -> None:
    code, output = project.run_checks()

    assert code == 1
    assert "Incomplete: tests\n  - No test ran." in output
    assert "Failed:" not in output


def test_missing_required_group_is_incomplete(project: Project) -> None:
    project.write("tests/test_a.py", _PASSING_TEST)
    project.configure('[tool.code-checks.required-test-groups]\nsearch = ["tests/test_search.py"]')

    code, output = project.run_checks()

    assert code == 1
    assert "Incomplete: tests\n  - Required group search: no test ran in tests/test_search.py" in output


def test_required_skip_beside_passing_tests_is_incomplete(project: Project) -> None:
    project.write("tests/test_a.py", _PASSING_TEST)
    project.write("tests/test_search.py", _SKIPPED_TEST)

    code, output = project.run_checks()

    assert code == 1
    assert "Incomplete: tests\n  - Required test skipped: tests/test_search.py::test_search (needs Java 21)" in output


def test_optional_skip_passes_and_shows_its_reason(project: Project) -> None:
    project.write("tests/test_a.py", _PASSING_TEST)
    project.write("tests/test_search.py", _SKIPPED_TEST)
    project.configure('[tool.code-checks]\noptional-tests = ["tests/test_search.py::test_search"]')

    code, output = project.run_checks()

    assert code == 0, output
    assert "Optional test skipped: tests/test_search.py::test_search (needs Java 21)" in output


def test_two_independent_problems_show_in_one_run(project: Project) -> None:
    project.write("tests/test_a.py", "def test_fails() -> None:\n    assert False\n")
    project.write("sample/unused.py", "import os\n")

    code, output = project.run_checks()

    assert code == 1
    assert "Failed: lint\n" in output
    assert "Failed: tests\n  - tests/test_a.py::test_fails\n" in output
    assert "Incomplete:" not in output


def test_failed_test_does_not_hide_a_required_skip(project: Project) -> None:
    project.write("tests/test_a.py", "def test_fails() -> None:\n    assert False\n")
    project.write("tests/test_search.py", _SKIPPED_TEST)

    code, output = project.run_checks()

    assert code == 1
    assert "Failed: tests\n" in output
    assert "Incomplete: tests\n" in output


def test_file_that_does_not_load_is_incomplete_and_names_the_missing_module(project: Project) -> None:
    project.write("tests/test_a.py", "import no_such_module\n")

    code, output = project.run_checks()

    assert code == 1
    assert "Tests did not load: tests/test_a.py (ModuleNotFoundError: No module named 'no_such_module')" in output


def test_skipped_file_is_incomplete(project: Project) -> None:
    project.write("tests/test_a.py", _PASSING_TEST)
    project.write("tests/test_b.py", 'import pytest\n\npytest.importorskip("no_such_module")\n')

    code, output = project.run_checks()

    assert code == 1
    assert "Required test skipped: tests/test_b.py (could not import 'no_such_module'" in output


def test_expected_failure_counts_as_a_test_that_ran(project: Project) -> None:
    project.write(
        "tests/test_a.py",
        'import pytest\n\n\n@pytest.mark.xfail(reason="known bug")\ndef test_a() -> None:\n    assert False\n',
    )

    code, output = project.run_checks()

    assert code == 0, output
    assert "Expected failure: tests/test_a.py::test_a (known bug)" in output


_IMPORT_CONTRACT = """
[tool.importlinter]
root_package = "sample"

[[tool.importlinter.contracts]]
name = "Models do not import tools"
type = "forbidden"
source_modules = ["sample.models"]
forbidden_modules = ["sample.tools"]
"""


def test_forbidden_import_fails_and_the_reverse_direction_passes(project: Project) -> None:
    project.configure(_IMPORT_CONTRACT)
    project.write("tests/test_a.py", _PASSING_TEST)
    project.write("sample/models.py", "VALUE = 1\n")
    project.write("sample/tools.py", "import sample.models\n\nprint(sample.models.VALUE)\n")

    allowed_code, allowed_output = project.run_checks()
    project.write("sample/models.py", "import sample.tools\n\nprint(sample.tools)\n")
    project.write("sample/tools.py", "VALUE = 1\n")
    forbidden_code, forbidden_output = project.run_checks()

    assert allowed_code == 0, allowed_output
    assert forbidden_code == 1
    assert "Failed: imports\n" in forbidden_output
    assert "sample.models -> sample.tools (l.1)" in forbidden_output


def test_import_check_that_cannot_run_is_incomplete(project: Project) -> None:
    project.configure(_IMPORT_CONTRACT.replace("sample", "no_such_package"))
    project.write("tests/test_a.py", _PASSING_TEST)

    code, output = project.run_checks()

    assert code == 1
    assert "Incomplete: imports\n" in output


def test_duplication_alone_passes_and_shows_its_locations(project: Project) -> None:
    project.write("tests/test_a.py", _PASSING_TEST)
    lines = "".join(f"    total = total * {number} + len(str(total)) - {number}\n" for number in range(1, 13))
    for name in ("first", "second"):
        project.write(f"sample/{name}.py", f"def calculate(total: int) -> int:\n{lines}    return total\n")

    code, output = project.run_checks()

    assert code == 0, output
    assert "jscpd found copied code" in output
    assert "sample/first.py [1:" in output
    assert "sample/second.py [1:" in output


def test_misspelled_setting_is_incomplete(project: Project) -> None:
    project.write("tests/test_a.py", _PASSING_TEST)
    project.configure('[tool.code-checks]\noptional-test = ["tests/test_a.py"]')

    code, output = project.run_checks()

    assert code == 1
    assert "Incomplete: settings\n  - unknown settings in [tool.code-checks]: optional-test" in output


def test_missing_tool_is_incomplete(project: Project, tmp_path_factory: pytest.TempPathFactory) -> None:
    """The environment of this project has Python but none of the tools."""
    environment = tmp_path_factory.mktemp("environment") / "venv"
    venv.create(environment)
    project.env["UV_PROJECT_ENVIRONMENT"] = str(environment)

    code, output = project.run_checks()

    assert code == 1
    assert "Incomplete: types\n  - ty is not installed." in output


@pytest.mark.parametrize("stop", ["os._exit(0)", 'pytest.exit("stop", returncode=0)'])
def test_run_that_stops_early_is_incomplete(project: Project, stop: str) -> None:
    project.write(
        "tests/test_a.py",
        f"import os\n\nimport pytest\n\nprint(os, pytest)\n\n\ndef test_first() -> None:\n    assert True\n\n\n"
        f"def test_stops() -> None:\n    {stop}\n\n\ndef test_last() -> None:\n    assert False\n",
    )

    code, output = project.run_checks()

    assert code == 1
    assert "Incomplete: tests\n" in output


def test_test_that_never_ran_is_named(project: Project) -> None:
    project.write(
        "tests/test_a.py", 'import pytest\n\n\ndef test_a() -> None:\n    pytest.exit("stop", returncode=0)\n'
    )
    project.write("tests/test_b.py", _PASSING_TEST)

    _, output = project.run_checks()

    assert "Required test did not run: tests/test_b.py::test_passes" in output


def test_fixture_error_is_incomplete_and_names_the_cause(project: Project) -> None:
    project.write(
        "tests/test_a.py",
        "import pytest\n\n\n@pytest.fixture\ndef service() -> None:\n"
        '    raise ConnectionError("search service is not running")\n\n\n'
        "def test_search(service: None) -> None:\n    assert True\n",
    )

    code, output = project.run_checks()

    assert code == 1
    assert (
        "Incomplete: tests\n  - Required test did not start: tests/test_a.py::test_search "
        "(ConnectionError: search service is not running)"
    ) in output
    assert "Failed:" not in output


def test_import_contracts_in_their_own_file_apply(project: Project) -> None:
    project.write("tests/test_a.py", _PASSING_TEST)
    project.write("sample/models.py", "import sample.tools\n\nprint(sample.tools)\n")
    project.write("sample/tools.py", "VALUE = 1\n")
    project.write(
        ".importlinter",
        "[importlinter]\nroot_package = sample\n\n[importlinter:contract:1]\nname = Boundary\ntype = forbidden\n"
        "source_modules = sample.models\nforbidden_modules = sample.tools\n",
    )

    code, output = project.run_checks()

    assert code == 1
    assert "Failed: imports\n" in output


@pytest.mark.parametrize(
    "toml", ["[tool]\ncode-checks = 1", '[tool.code_checks.required-test-groups]\nsearch = ["tests/test_search.py"]']
)
def test_wrong_settings_table_is_incomplete(project: Project, toml: str) -> None:
    project.write("tests/test_a.py", _PASSING_TEST)
    project.configure(toml)

    code, output = project.run_checks()

    assert code == 1
    assert "Incomplete: settings\n" in output


def test_environment_that_uv_cannot_build_is_incomplete(
    project: Project, tmp_path_factory: pytest.TempPathFactory
) -> None:
    project.write(
        "pyproject.toml", _PYPROJECT.replace('version = "0"', 'version = "0"\ndependencies = ["no-such-tool"]')
    )
    project.env["UV_PROJECT_ENVIRONMENT"] = str(tmp_path_factory.mktemp("environment") / "venv")
    del project.env["UV_NO_SYNC"], project.env["UV_FROZEN"]

    code, output = project.run_checks()

    assert code == 1
    assert "Incomplete: the checks could not start." in output
