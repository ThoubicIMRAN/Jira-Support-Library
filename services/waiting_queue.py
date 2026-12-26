"""Waiting-on-customer tracking: state, requested items, nudges and reply detection.

Pure rules (business days, buckets, nudge cap) are kept free of I/O so they can be tested.
Nothing is sent automatically: a nudge is only *recorded* after the agent has previewed and
confirmed it in the UI.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

from sqlalchemy import DateTime, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from database import Base, SessionLocal, engine, utcnow, ensure_tables
from services.audit_service import record as audit

logger = logging.getLogger(__name__)

NUDGE_CAP = 3  # after this many nudges the ticket moves to "propose close"
NUDGE_BUSINESS_DAYS = 2
WAITING_OLD_DAYS = 3
MAX_ITEMS = 20
MAX_ITEM_LEN = 200

REMINDER_TEMPLATES = {
    1: "Hello @R,\n\nJust following up on our earlier request. Could you share the items listed below so we can continue?\n\n{items}\n\nBest regards,\n@NAME",
    2: "Hello @R,\n\nWe have not heard back yet. The items below are still needed to move this forward:\n\n{items}\n\nBest regards,\n@NAME",
    3: "Hello @R,\n\nWe have not received the information needed to continue, so we will close this request if we do not hear back. The items still outstanding:\n\n{items}\n\nBest regards,\n@NAME",
}


class WaitingTicket(Base):
    __tablename__ = "ticket_waiting"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    ticket_key: Mapped[str] = mapped_column(String(64), index=True)
    project_key: Mapped[str] = mapped_column(String(40), default="")
    requested_json: Mapped[str] = mapped_column(Text, default="[]")
    checked_json: Mapped[str] = mapped_column(Text, default="[]")
    parked_note: Mapped[str] = mapped_column(Text, default="")
    waiting_since: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    nudge_count: Mapped[int] = mapped_column(Integer, default=0)
    next_nudge_on: Mapped[str | None] = mapped_column(String(10), nullable=True)
    customer_replied_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


def _ensure_table() -> None:
    try:
        ensure_tables(WaitingTicket)
    except Exception:
        logger.exception("Could not ensure ticket_waiting table")


# --------------------------------------------------------------------------- #
# Pure rules
# --------------------------------------------------------------------------- #
def add_business_days(start: date, days: int, holidays: Iterable[date] = ()) -> date:
    """Return the date ``days`` business days after ``start`` (Mon-Fri, minus holidays)."""
    skip = set(holidays)
    current = start
    remaining = int(days)
    while remaining > 0:
        current += timedelta(days=1)
        if current.weekday() < 5 and current not in skip:
            remaining -= 1
    return current


def _holidays(project_key: str) -> list[date]:
    """Project holiday calendar; a failure here must not block a reminder timer."""
    from services.project_calendar import holiday_dates

    try:
        return holiday_dates(project_key or "")
    except Exception:  # noqa: BLE001
        logger.warning("holiday calendar unavailable", exc_info=True)
        return []


def clean_items(raw: Iterable[str]) -> list[str]:
    out: list[str] = []
    for item in raw or []:
        text = str(item or "").strip()[:MAX_ITEM_LEN]
        if text and text not in out:
            out.append(text)
    return out[:MAX_ITEMS]


def bucket_for(row: dict[str, Any], today: date) -> str:
    """One bucket per ticket: reply | propose_close | paused | reminder_due | aged | waiting."""
    if row.get("customer_replied_at"):
        return "reply"
    if int(row.get("nudge_count") or 0) >= NUDGE_CAP:
        return "propose_close"
    nxt = row.get("next_nudge_on")
    if nxt and date.fromisoformat(nxt) <= today:
        return "paused" if row.get("paused") else "reminder_due"
    since = row.get("waiting_since")
    if since and (today - since.date()).days >= WAITING_OLD_DAYS:
        return "aged"
    return "waiting"


def bucketize(rows: list[dict[str, Any]], today: date) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {
        k: [] for k in ("reply", "reminder_due", "paused", "aged", "propose_close", "waiting")
    }
    for row in rows:
        out[bucket_for(row, today)].append(row)
    return out


def outstanding(requested: list[str], checked: list[str]) -> list[str]:
    done = set(checked)
    return [item for item in requested if item not in done]


def reminder_draft(stage: int, items: list[str]) -> str:
    """Approved template for the 1st, 2nd or final nudge. Always previewed before use."""
    stage = min(max(int(stage), 1), 3)
    bullets = "\n".join(f"- {i}" for i in items) or "- (no items recorded)"
    return REMINDER_TEMPLATES[stage].replace("{items}", bullets)


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #
def _as_dict(row: WaitingTicket) -> dict[str, Any]:
    return {
        "id": row.id,
        "ticket_key": row.ticket_key,
        "project_key": row.project_key,
        "requested": json.loads(row.requested_json or "[]"),
        "checked": json.loads(row.checked_json or "[]"),
        "parked_note": row.parked_note or "",
        "waiting_since": row.waiting_since,
        "nudge_count": row.nudge_count or 0,
        "next_nudge_on": row.next_nudge_on,
        "customer_replied_at": row.customer_replied_at,
    }


def list_waiting(user_id: int) -> list[dict[str, Any]]:
    _ensure_table()
    with SessionLocal() as db:
        rows = db.scalars(
            select(WaitingTicket)
            .where(WaitingTicket.user_id == user_id)
            .order_by(WaitingTicket.waiting_since)
        ).all()
        return [_as_dict(r) for r in rows]


def set_waiting(
    user_id: int,
    ticket_key: str,
    project_key: str,
    requested: Iterable[str],
    *,
    today: date | None = None,
) -> None:
    """One click: mark waiting, record what was asked, start the nudge timer."""
    items = clean_items(requested)
    if not items:
        raise ValueError("Record at least one item you asked the customer for.")
    _ensure_table()
    today = today or date.today()
    with SessionLocal() as db:
        row = db.scalar(
            select(WaitingTicket).where(
                WaitingTicket.user_id == user_id, WaitingTicket.ticket_key == ticket_key
            )
        )
        if row is None:
            row = WaitingTicket(user_id=user_id, ticket_key=ticket_key)
            db.add(row)
        row.project_key = (project_key or "").upper()[:40]
        row.requested_json = json.dumps(items, ensure_ascii=False)
        row.checked_json = json.dumps([i for i in items if i in json.loads(row.checked_json or "[]")])
        row.waiting_since = datetime.now(timezone.utc)
        row.nudge_count = 0
        row.next_nudge_on = add_business_days(
            today, NUDGE_BUSINESS_DAYS, holidays=_holidays(project_key)
        ).isoformat()
        row.customer_replied_at = None
        audit(db, user_id, "waiting_set", "ticket", ticket_key, f"items={len(items)}")
        db.commit()


def clear_waiting(user_id: int, ticket_key: str, *, reason: str = "cleared") -> None:
    _ensure_table()
    with SessionLocal() as db:
        row = db.scalar(
            select(WaitingTicket).where(
                WaitingTicket.user_id == user_id, WaitingTicket.ticket_key == ticket_key
            )
        )
        if row is not None:
            audit(db, user_id, "waiting_clear", "ticket", ticket_key, reason)
            db.delete(row)
            db.commit()


def set_checked(user_id: int, ticket_key: str, checked: Iterable[str]) -> None:
    _ensure_table()
    with SessionLocal() as db:
        row = db.scalar(
            select(WaitingTicket).where(
                WaitingTicket.user_id == user_id, WaitingTicket.ticket_key == ticket_key
            )
        )
        if row is None:
            return
        requested = set(json.loads(row.requested_json or "[]"))
        row.checked_json = json.dumps([i for i in clean_items(checked) if i in requested])
        db.commit()


def park_note(user_id: int, ticket_key: str, note: str) -> None:
    """Partial-answer parking: remember what the customer has said so far."""
    _ensure_table()
    with SessionLocal() as db:
        row = db.scalar(
            select(WaitingTicket).where(
                WaitingTicket.user_id == user_id, WaitingTicket.ticket_key == ticket_key
            )
        )
        if row is not None:
            row.parked_note = (note or "").strip()[:2000]
            db.commit()


def record_nudge(user_id: int, ticket_key: str, *, today: date | None = None) -> int:
    """Call only after the agent confirmed the sent reminder. Returns the new nudge count."""
    _ensure_table()
    today = today or date.today()
    with SessionLocal() as db:
        row = db.scalar(
            select(WaitingTicket).where(
                WaitingTicket.user_id == user_id, WaitingTicket.ticket_key == ticket_key
            )
        )
        if row is None:
            raise ValueError("This ticket is not marked as waiting.")
        row.nudge_count = (row.nudge_count or 0) + 1
        row.next_nudge_on = (
            None
            if row.nudge_count >= NUDGE_CAP
            else add_business_days(
                today, NUDGE_BUSINESS_DAYS, holidays=_holidays(row.project_key)
            ).isoformat()
        )
        audit(db, user_id, "waiting_nudge", "ticket", ticket_key, f"n={row.nudge_count}")
        db.commit()
        return int(row.nudge_count)


def mark_replied(user_id: int, ticket_key: str, replied_at: str) -> None:
    _ensure_table()
    with SessionLocal() as db:
        row = db.scalar(
            select(WaitingTicket).where(
                WaitingTicket.user_id == user_id, WaitingTicket.ticket_key == ticket_key
            )
        )
        if row is not None and not row.customer_replied_at:
            row.customer_replied_at = replied_at[:40]
            db.commit()


def new_customer_reply(
    comments: list[dict[str, Any]], *, since_iso: str, my_account_id: str | None
) -> str | None:
    """Return the timestamp of the first public comment after ``since_iso`` not written by me."""
    since = _parse(since_iso)
    if since is None:
        return None
    for c in sorted(comments or [], key=lambda c: c.get("created") or ""):
        if not c.get("public", True):
            continue  # internal notes are not customer replies
        if my_account_id and c.get("author_id") == my_account_id:
            continue
        created = _parse(c.get("created") or "")
        if created and created > since:
            return c.get("created")
    return None


def _parse(raw: str | None) -> datetime | None:
    if not raw:
        return None
    text = str(raw).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
