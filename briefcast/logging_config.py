import logging

from rich.console import Console
from rich.logging import RichHandler

from briefcast.config import Settings

# Shared with cli.py Progress bars — must be same instance to avoid Rich output corruption.
console = Console()

_VALID_LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


def setup_logging() -> None:
    """Configure logging for CLI use. Only affects 'briefcast' logger; root stays at WARNING."""
    level_str = Settings().log_level.upper()
    level = _VALID_LEVELS.get(level_str, logging.INFO)

    handler = RichHandler(console=console, rich_tracebacks=True, show_path=False)
    handler.setFormatter(logging.Formatter("%(message)s", datefmt="[%H:%M:%S]"))

    root = logging.getLogger()
    for h in root.handlers[:]:
        root.removeHandler(h)
    root.addHandler(handler)
    root.setLevel(logging.WARNING)

    logging.getLogger("briefcast").setLevel(level)

    if level_str not in _VALID_LEVELS:
        logging.getLogger("briefcast").warning("Invalid LOG_LEVEL %r — using INFO", level_str)
