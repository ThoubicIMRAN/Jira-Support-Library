"""Lightweight timing for slow paths. Logs any timed block that takes longer than the threshold.

Use ``with timed("name"):`` around work that can be slow (queries, Jira calls, page sections).
Each page run logs one line with the total, so slow pages can be found in the normal log.
"""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager

logger = logging.getLogger("perf")
SLOW_MS = 250.0


@contextmanager
def timed(name: str, *, threshold_ms: float = SLOW_MS):
    start = time.perf_counter()
    try:
        yield
    finally:
        ms = (time.perf_counter() - start) * 1000.0
        if ms >= threshold_ms:
            logger.info("slow %s %.0f ms", name, ms)
