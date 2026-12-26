"""Run the background sender for the Jira Support Library.

    python scripts/run_outbox_worker.py            # loop forever, every OUTBOX_INTERVAL_SECONDS
    python scripts/run_outbox_worker.py --once     # one pass, for cron or a scheduled task

Run one process only. Two processes could both pick the same message; the idempotency key stops
a duplicate post, but a single worker keeps the logs readable. On Windows, run it with NSSM or
Task Scheduler (see docs/OPERATIONS.md).
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import OUTBOX_INTERVAL_SECONDS  # noqa: E402
from database import init_db  # noqa: E402
from services.outbox_worker import run_once  # noqa: E402

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("outbox")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="process the queue once and exit")
    args = parser.parse_args()
    init_db()
    while True:
        try:
            counts = run_once()
            log.info("pass complete: %s", counts)
        except Exception:  # noqa: BLE001 - keep the loop alive; the error is logged with its traceback
            log.exception("pass failed")
        if args.once:
            return 0
        time.sleep(max(30, OUTBOX_INTERVAL_SECONDS))


if __name__ == "__main__":
    raise SystemExit(main())
