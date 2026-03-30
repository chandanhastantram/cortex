"""
Cortex Logger — beautiful structured logging via Rich.
"""
import logging
import sys
from rich.logging import RichHandler
from rich.console import Console

console = Console()

def setup_logger(name: str = "cortex", level: str = "INFO") -> logging.Logger:
    """Create a Rich-formatted logger."""
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    if not logger.handlers:
        handler = RichHandler(
            console=console,
            show_time=True,
            show_path=False,
            markup=True,
            rich_tracebacks=True,
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)

    return logger


log = setup_logger()
