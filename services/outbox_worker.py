"""Background sender: posts due outbox messages to Jira, inside the reminder window only.

Rules:
  * Only rows in the outbox table are sent, and only when their not_before time has passed.
  * Customer-facing rows wait for the reminder window (weekdays, configured hours and zone).
  * The second satisfaction request is skipped when the customer has replied or a score exists.
  * A reminder is skipped when its ticket is paused.
  * A failed send is retried after 15 minutes, up to OUTBOX_MAX_ATTEMPTS, then marked failed.
  * Every send carries an idempotency key, so a retry after a timeout cannot post twice.

Run exactly one worker process (scripts/run_outbox_worker.py).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Callable

from config import (
    OUTBOX_MAX_ATTEMPTS,
    REMINDER_END_HOUR,
    REMINDER_START_HOUR,
    REMINDER_TIMEZONE,
)
from services import outbox as ob
from services import reminder_window as rw
from utils.errors import log_ignored

logger = logging.getLogger(__name__)
RETRY_AFTER = timedelta(minutes=15)


def _default_send(item: dict) -> None:
    from services.jira_service import add_comment

    add_comment(
        item["user_id"],
        item["ticket_key"],
        item["body"],
        internal=item["internal"],
        idempotency_key=f"outbox-{item['id']}",
    )


def _default_responded(item: dict) -> bool:
    """True when the customer has answered the first request, or a score is already recorded."""
    from services import csat, waiting_queue as wq
    from services.jira_service import list_comments, my_account_id

    if csat.has_score(item["ticket_key"]):
        return True
    first = ob.sent_for(item["ticket_key"], ob.KIND_SAT_FIRST)
    if first is None or first["sent_at"] is None:
        return False
    me = my_account_id(item["user_id"])
    comments = list_comments(item["user_id"], item["ticket_key"])
    return wq.new_customer_reply(comments, since_iso=first["sent_at"].isoformat(), my_account_id=me) is not None


def _default_paused(item: dict) -> bool:
    from services import followups

    return item["ticket_key"] in followups.paused_tickets(item["user_id"])


def run_once(
    now: datetime | None = None,
    *,
    send: Callable[[dict], None] | None = None,
    responded: Callable[[dict], bool] | None = None,
    paused: Callable[[dict], bool] | None = None,
) -> dict[str, int]:
    """Process every due message once. Returns counts for logging and tests."""
    now = now or datetime.now(timezone.utc)
    send = send or _default_send
    responded = responded or _default_responded
    paused = paused or _default_paused
    counts = {"sent": 0, "skipped": 0, "deferred": 0, "failed": 0, "retry": 0}
    inside = rw.in_window(now, REMINDER_TIMEZONE, REMINDER_START_HOUR, REMINDER_END_HOUR)

    for item in ob.due(now):
        kind = item["kind"]
        if kind in ob.CUSTOMER_KINDS and not inside:
            opens = rw.next_window_start(now, REMINDER_TIMEZONE, REMINDER_START_HOUR, REMINDER_END_HOUR)
            ob.mark(item["id"], ob.PENDING, not_before=opens)
            counts["deferred"] += 1
            continue
        try:
            if kind == ob.KIND_SAT_REMINDER and responded(item):
                ob.mark(item["id"], ob.SKIPPED)
                counts["skipped"] += 1
                continue
            if kind == ob.KIND_REMINDER and paused(item):
                ob.mark(item["id"], ob.SKIPPED)
                counts["skipped"] += 1
                continue
            send(item)
        except Exception as exc:  # noqa: BLE001 - recorded on the row, never crashes the loop
            logger.warning("outbox %s failed", item["id"], exc_info=True)
            attempts = item["attempts"] + 1
            message = f"{type(exc).__name__}: {exc}"
            if attempts >= OUTBOX_MAX_ATTEMPTS:
                ob.mark(item["id"], ob.FAILED, error=message)
                counts["failed"] += 1
            else:
                ob.mark(item["id"], ob.PENDING, error=message, not_before=now + RETRY_AFTER)
                counts["retry"] += 1
            continue

        ob.mark(item["id"], ob.SENT)
        counts["sent"] += 1
        if kind == ob.KIND_REMINDER:
            _record_nudge(item)
    return counts


def _record_nudge(item: dict) -> None:
    from services import waiting_queue as wq

    try:
        wq.record_nudge(item["user_id"], item["ticket_key"])
    except Exception:  # noqa: BLE001 - the ticket may no longer be tracked
        log_ignored(__name__)
