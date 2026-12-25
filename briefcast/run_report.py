"""What a run shows on the screen: one line for each step, then the cost, the result or the error."""

import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from rich.console import Console
from rich.status import Status
from rich.text import Text

from briefcast.errors import BriefcastError


def _format_cost(cost: float) -> str:
    # Most summaries cost less than a cent, and "$0.00" would look like a free step.
    return "<$0.01" if 0 < cost < 0.01 else f"${cost:.2f}"


def format_duration(seconds: float) -> str:
    """Return the length of a podcast in minutes, or in seconds if it is shorter than a minute."""
    return f"{seconds:.0f} s" if seconds < 60 else f"{seconds / 60:.0f} min"


class Step:
    """A running step. Its line is complete when the step has called `finish`."""

    def __init__(self, name: str, status: Status) -> None:
        self._name = name
        self._status = status
        self.result = ""
        self.cost: float | None = None
        self.saved = False

    def show_progress(self, progress: str) -> None:
        self._status.update(Text(f"{self._name}  {progress}"))

    def finish(self, result: str, *, cost: float | None = None, saved: bool = False) -> None:
        """Set what the line of this step shows. A step without a cost is free."""
        self.result = result
        self.cost = cost
        self.saved = saved


class RunReport:
    """Shows a run while it goes on, and adds up its cost."""

    def __init__(self, console: Console) -> None:
        self._console = console
        self._total_cost = 0.0
        self._unfinished_step: str | None = None

    def _print(self, line: str = "", style: str = "") -> None:
        # Text shows brackets in a title or path as they are. A soft wrap keeps a long path in one piece.
        self._console.print(Text(line, style=style), soft_wrap=True)

    def start(self, title: str) -> None:
        self._print(title, "bold")
        self._print()

    @contextmanager
    def step(self, name: str) -> Generator[Step]:
        """Show a moving indicator while the step runs, and its line when it is complete.

        If the step raises an error, `show_error` shows the line instead.
        """
        self._unfinished_step = name
        start = time.monotonic()
        with self._console.status(Text(name)) as status:
            step = Step(name, status)
            yield step
        self._unfinished_step = None
        cost = "saved" if step.saved else "" if step.cost is None else _format_cost(step.cost)
        self._total_cost += step.cost or 0.0
        self._print(f"✓ {name:<12} {step.result:<18} {cost:<7} {time.monotonic() - start:>3.0f} s")

    def finish(self, output_path: Path) -> None:
        self._print()
        self._print(f"Total {_format_cost(self._total_cost)}")
        current_folder = Path.cwd()
        is_inside = output_path.is_relative_to(current_folder)
        self._print(str(output_path.relative_to(current_folder) if is_inside else output_path))

    def show_error(self, error: BriefcastError, mark: str = "✗") -> None:
        """Mark the step that did not finish, and say what happened and what to do next."""
        step_name = "" if self._unfinished_step is None else f"{self._unfinished_step:<12} "
        self._print(f"{mark} {step_name}{error}", "bold")
        self._print(f"  {error.solution}")
