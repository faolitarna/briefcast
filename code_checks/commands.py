"""Runs one check tool and turns its exit code into a result."""

import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

# A check that hangs must not block a commit forever.
_TIMEOUT_SECONDS = 600


@dataclass
class Result:
    """What one check found. A check passes if both `failed` and `incomplete` are empty."""

    name: str
    output: str = ""
    failed: list[str] = field(default_factory=list)
    incomplete: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class CommandRun:
    """`problem` says why the command did not finish. It is empty if the command returned an exit code."""

    tool: str
    code: int
    output: str
    problem: str = ""

    def explain(self) -> str:
        return self.problem or f"{self.tool} could not run (exit code {self.code})."


def run_command(tool: str, *args: str, env: dict[str, str] | None = None) -> CommandRun:
    """Run a tool from this Python environment, so that uv.lock sets its version."""
    executable = Path(sys.executable).with_name(tool)
    if not executable.exists():
        return CommandRun(tool, -1, "", f"{tool} is not installed. Add it to the dev dependencies and run `uv sync`.")
    try:
        # S603: safe, because no shell runs, and this package sets every command.
        run = subprocess.run(  # noqa: S603
            [executable, *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return CommandRun(tool, -1, "", f"{tool} did not finish in {_TIMEOUT_SECONDS} seconds.")
    return CommandRun(tool, run.returncode, run.stdout)
