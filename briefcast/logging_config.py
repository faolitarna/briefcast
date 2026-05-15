import logging
import os

from rich.console import Console
from rich.logging import RichHandler

console = Console()


def setup_logging() -> None:
    level_str = os.environ.get("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_str, None)
    invalid = not isinstance(level, int)
    if invalid:
        level = logging.INFO

    handler = RichHandler(console=console, rich_tracebacks=True, show_path=False)
    handler.setFormatter(logging.Formatter("%(message)s", datefmt="[%H:%M:%S]"))

    root = logging.getLogger()
    for h in root.handlers[:]:
        root.removeHandler(h)
    root.addHandler(handler)
    root.setLevel(logging.WARNING)

    logging.getLogger("briefcast").setLevel(level)

    if invalid:
        logging.getLogger("briefcast").warning(
            "Invalid LOG_LEVEL %r — using INFO", level_str
        )
