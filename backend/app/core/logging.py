"""Application logging configuration."""

import logging


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger formatting and level."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
