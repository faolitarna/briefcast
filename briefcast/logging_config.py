import logging
import os

from rich.console import Console
from rich.logging import RichHandler

# Shared with cli.py Progress bars — must be same instance to avoid Rich output corruption.
console = Console()


def setup_logging() -> None:
    """Configure logging for CLI entry point. Only affects the 'briefcast' logger; root stays at WARNING to suppress chatty third-party libs."""
    _VALID_LEVELS = {"DEBUG": logging.DEBUG, "INFO": logging.INFO, "WARNING": logging.WARNING, "ERROR": logging.ERROR, "CRITICAL": logging.CRITICAL}
    level_str = os.environ.get("LOG_LEVEL", "INFO").upper()
    if level_str in _VALID_LEVELS:
        level = _VALID_LEVELS[level_str]
        invalid = False
    else:
        level = logging.INFO
        invalid = True

    handler = RichHandler(console=console, rich_tracebacks=True, show_path=False)
    handler.setFormatter(logging.Formatter("%(message)s", datefmt="[%H:%M:%S]"))

    root = logging.getLogger()
    for h in root.handlers[:]:
        root.removeHandler(h)
    root.addHandler(handler)
    root.setLevel(logging.WARNING)

    logging.getLogger("briefcast").setLevel(level)

    if invalid:
        logging.getLogger("briefcast").warning("Invalid LOG_LEVEL %r — using INFO", level_str)
