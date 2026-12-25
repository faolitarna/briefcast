import logging

from rich.console import Console
from rich.logging import RichHandler

# The run report uses the same console, because two consoles would write over each other.
console = Console(highlight=False)


def setup_logging(*, verbose: bool) -> None:
    """Show warnings, and with verbose also the technical details of briefcast, with timestamps."""
    handler = RichHandler(
        console=console,
        show_path=False,
        show_time=verbose,
        omit_repeated_times=False,
        log_time_format="[%H:%M:%S]",
    )
    handler.setFormatter(logging.Formatter("%(message)s"))

    root = logging.getLogger()
    for old_handler in root.handlers[:]:
        root.removeHandler(old_handler)
    root.addHandler(handler)
    # Other packages show only warnings, because their details can contain request headers.
    root.setLevel(logging.WARNING)

    logging.getLogger("briefcast").setLevel(logging.DEBUG if verbose else logging.WARNING)
