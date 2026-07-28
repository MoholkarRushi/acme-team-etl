"""Structured logging (INFO / WARN / ERROR) for actionable diagnostics.

A single helper configures a consistent, timestamped, level-prefixed format so
that every job's output is greppable and troubleshooting is straightforward.
"""
from __future__ import annotations

import logging
import sys

_CONFIGURED = False
_FORMAT = "%(asctime)s | %(levelname)-5s | %(name)s | %(message)s"


def get_logger(name: str, level: int = logging.INFO) -> logging.Logger:
    """Return a process-wide configured logger.

    Logs go to stdout so they are captured by ``tee``/``kubectl logs`` exactly
    as the workshop's "How To Test" examples expect.
    """
    global _CONFIGURED
    if not _CONFIGURED:
        handler = logging.StreamHandler(stream=sys.stdout)
        handler.setFormatter(logging.Formatter(_FORMAT))
        root = logging.getLogger()
        root.handlers.clear()
        root.addHandler(handler)
        root.setLevel(level)
        _CONFIGURED = True
    return logging.getLogger(name)
