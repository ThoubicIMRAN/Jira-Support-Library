"""Outbox: customer-facing comments that the background sender posts to Jira.

Two kinds of entry:
  * approved at queue time by the agent (reminders, escalations, no-response close), or
  * queued automatically after a ticket is resolved (satisfaction requests).

The sender never posts anything that is not in this table, and every row carries the user whose
Jira credentials are used. Duplicate queueing for the same ticket and kind is refused.

Templates below are drafts. The team should approve their wording before enabling them.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Boolean, DateTime, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from database import Base, SessionLocal, engine, utcnow, ensure_tables
from services.audit_service import record as audit
from utils.errors import log_ignored

KIND_SAT_FIRST = "satisfaction_1"
KIND_SAT_REMINDER = "satisfaction_2"
KIND_REMINDER = "reminder"
KIND_ESCALATION = "escalation"
KIND_NO_RESPONSE = "no_response_close"
CUSTOMER_KINDS = {KIND_SAT_FIRST, KIND_SAT_REMINDER, KIND_REMINDER, KIND_NO_RESPONSE}

PENDING, SENT, FAILED, CANCELLED, SKIPPED = "pending", "sent", "failed", "cancelled", "skipped"

TEMPLATES = {
    KIND_SAT_FIRST: (
        "Hello @R,\n\n"
        "Your request has been resolved. To help us improve, please reply with a score from 1 (poor) "
        "to 5 (excellent) for how well it was handled, and tell us in one line if anything is still not right.\n\n"
        "Thank you,\n@NAME"
    ),
    KIND_SAT_REMINDER: (
        "Hello @R,\n\n"
        "A quick reminder: we would value your feedback on the recent resolution. Reply with a score from "
        "1 to 5 when you have a moment. If the issue has come back, reply here and we will look again.\n\n"
        "Thank you,\n@NAME"
    ),
    KIND_NO_RESPONSE: (
        "Hello @R,\n\n"
        "We have not received the information we need to continue, so we are closing this request for now. "
        "Reply on this ticket at any time and we will reopen it.\n\n"
        "Best regards,\n@NAME"
    ),
}


class OutboxMessage(Base):
    __tablename__ = "outbox_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    ticket_key: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    body: Mapped[str] = mapped_column(Text)
    internal: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default=PENDING, index=True)
    not_before: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


def _ensure_table() -> None:
    try:
        ensure_tables(OutboxMessage)
    except Exception:  # noqa: BLE001
        log_ignored(__name__)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def enqueue(
    user_id: int,
    ticket_key: str,
    kind: str,
    body: str,
    *,
    not_before: datetime | None = None,
    internal: bool = False,
) -> int | None:
    """Queue one message. Returns None when the same kind is already queued or sent for the ticket."""
    _ensure_table()
    key = (ticket_key or "").strip().upper()[:64]
    with SessionLocal() as db:
        existing = db.scalar(
            select(OutboxMessage.id).where(
                OutboxMessage.ticket_key == key,
                OutboxMessage.kind == kind,
                OutboxMessage.status.in_([PENDING, SENT]),
            )
        )
        if existing:
            return None
        row = OutboxMessage(
            user_id=int(user_id),
            ticket_key=key,
            kind=kind,
            body=body.strip(),
            internal=bool(internal),
            status=PENDING,
            not_before=not_before or utcnow(),
        )
        db.add(row)
        db.flush()
        audit(db, user_id, "outbox_queue", "ticket", key, kind)
        db.commit()
        return int(row.id)


def enqueue_satisfaction(user_id: int, ticket_key: str, *, now: datetime | None = None, holidays=()) -> int | None:
    """After a resolve: the first request now, and one reminder on the next business day."""
    from config import SATISFACTION_REQUESTS_ENABLED
    from services.waiting_queue import add_business_days

    if not SATISFACTION_REQUESTS_ENABLED:
        return None
    now = now or datetime.now(timezone.utc)
    first = enqueue(user_id, ticket_key, KIND_SAT_FIRST, TEMPLATES[KIND_SAT_FIRST], not_before=now)
    next_day = add_business_days(now.date(), 1, holidays=holidays)
    enqueue(
        user_id,
        ticket_key,
        KIND_SAT_REMINDER,
        TEMPLATES[KIND_SAT_REMINDER],
        not_before=datetime(next_day.year, next_day.month, next_day.day, 9, 0, tzinfo=timezone.utc),
    )
    return first


def due(now: datetime, *, limit: int = 100) -> list[dict[str, Any]]:
    _ensure_table()
    with SessionLocal() as db:
        rows = db.scalars(
            select(OutboxMessage)
            .where(OutboxMessage.status == PENDING, OutboxMessage.not_before <= now)
            .order_by(OutboxMessage.not_before)
            .limit(limit)
        ).all()
        return [_as_dict(r) for r in rows]


def list_for_user(user_id: int, *, limit: int = 50) -> list[dict[str, Any]]:
    _ensure_table()
    with SessionLocal() as db:
        rows = db.scalars(
            select(OutboxMessage)
            .where(OutboxMessage.user_id == int(user_id))
            .order_by(OutboxMessage.created_at.desc())
            .limit(limit)
        ).all()
        return [_as_dict(r) for r in rows]


def cancel(user_id: int, message_id: int) -> bool:
    _ensure_table()
    with SessionLocal() as db:
        row = db.get(OutboxMessage, int(message_id))
        if row is None or row.user_id != int(user_id) or row.status != PENDING:
            return False
        row.status = CANCELLED
        audit(db, user_id, "outbox_cancel", "ticket", row.ticket_key, row.kind)
        db.commit()
        return True


def mark(message_id: int, status: str, *, error: str = "", not_before: datetime | None = None) -> None:
    _ensure_table()
    with SessionLocal() as db:
        row = db.get(OutboxMessage, int(message_id))
        if row is None:
            return
        # A send attempt (success or error) counts; a deferral to the reminder window does not.
        if status == SENT or error:
            row.attempts = (row.attempts or 0) + 1
        row.last_error = (error or "")[:300]
        if status == SENT:
            row.status = SENT
            row.sent_at = utcnow()
        elif status == PENDING and not_before is not None:
            row.status = PENDING
            row.not_before = not_before
        else:
            row.status = status
        db.commit()


def _as_dict(row: OutboxMessage) -> dict[str, Any]:
    return {
        "id": row.id,
        "user_id": row.user_id,
        "ticket_key": row.ticket_key,
        "kind": row.kind,
        "body": row.body,
        "internal": bool(row.internal),
        "status": row.status,
        "not_before": _aware(row.not_before),
        "attempts": row.attempts or 0,
        "last_error": row.last_error or "",
        "sent_at": _aware(row.sent_at) if row.sent_at else None,
    }


def sent_for(ticket_key: str, kind: str) -> dict | None:
    """The sent entry of this kind for the ticket (used to know when the first request went out)."""
    _ensure_table()
    key = (ticket_key or "").strip().upper()[:64]
    with SessionLocal() as db:
        row = db.scalar(
            select(OutboxMessage)
            .where(OutboxMessage.ticket_key == key, OutboxMessage.kind == kind, OutboxMessage.status == SENT)
            .order_by(OutboxMessage.sent_at.desc())
        )
        return _as_dict(row) if row else None

