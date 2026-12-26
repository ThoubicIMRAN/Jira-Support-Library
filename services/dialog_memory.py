"""Per-user memory for the Jira dialog: 'same as last ticket' defaults and quick-reply chips.

Stored per user only. Nothing here is posted or sent: chips fill the comment and transition
in the dialog, and the agent still presses Post.

Deliberately NOT remembered: the comment body, customer-specific bracket values, names, IDs or
attachments. Only visibility (customer / internal) and the time-spent pattern are reused.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import DateTime, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from database import Base, SessionLocal, engine, utcnow, ensure_tables
from services.audit_service import record as audit
from utils.errors import log_ignored

MAX_CHIPS = 5
MAX_CHIP_LABEL = 30
MAX_CHIP_BODY = 4000
TIME_RE = re.compile(r"^\d+(\.\d+)?\s*[mhd]?(\s*\d+\s*m)?$", re.IGNORECASE)
VISIBILITY = {"customer", "internal"}


class DialogMemoryError(ValueError):
    """Validation failure that is safe to show in the UI."""


class LastTicketSettings(Base):
    __tablename__ = "dialog_last_settings"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticket_key: Mapped[str] = mapped_column(String(64), default="")
    visibility: Mapped[str] = mapped_column(String(12), default="customer")
    time_pattern: Mapped[str] = mapped_column(String(20), default="")
    updated_at: Mapped[object] = mapped_column(DateTime(timezone=True), default=utcnow)


class QuickReplyChip(Base):
    __tablename__ = "dialog_quick_replies"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    slot: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(MAX_CHIP_LABEL))
    body: Mapped[str] = mapped_column(Text, default="")
    transition: Mapped[str] = mapped_column(String(120), default="")


def _ensure_tables() -> None:
    for model in (LastTicketSettings, QuickReplyChip):
        try:
            ensure_tables(model)
        except Exception:  # noqa: BLE001 - logged, the feature degrades to empty
            log_ignored(__name__)


# --------------------------------------------------------------------------- #
# Same as last ticket
# --------------------------------------------------------------------------- #
def clean_time_pattern(raw: str | None) -> str:
    """Keep a time-spent value like '15m' or '1h 30m'; anything else is not remembered."""
    text = (raw or "").strip()
    if not text or len(text) > 20 or not TIME_RE.match(text):
        return ""
    return text


def remember_post(user_id: int, ticket_key: str, visibility: str, time_raw: str | None) -> None:
    """Call after a successful post. Keeps visibility and the time pattern only."""
    _ensure_tables()
    vis = visibility if visibility in VISIBILITY else "customer"
    with SessionLocal() as db:
        row = db.get(LastTicketSettings, user_id)
        if row is None:
            row = LastTicketSettings(user_id=user_id)
            db.add(row)
        row.ticket_key = (ticket_key or "")[:64]
        row.visibility = vis
        row.time_pattern = clean_time_pattern(time_raw)
        row.updated_at = utcnow()
        db.commit()


def last_settings(user_id: int) -> dict[str, Any] | None:
    _ensure_tables()
    with SessionLocal() as db:
        row = db.get(LastTicketSettings, user_id)
        if row is None:
            return None
        return {
            "ticket_key": row.ticket_key,
            "visibility": row.visibility,
            "time_pattern": row.time_pattern,
        }


# --------------------------------------------------------------------------- #
# Quick-reply chips (up to five per user, one per slot)
# --------------------------------------------------------------------------- #
def list_chips(user_id: int) -> list[dict[str, Any]]:
    _ensure_tables()
    with SessionLocal() as db:
        rows = db.scalars(
            select(QuickReplyChip)
            .where(QuickReplyChip.user_id == user_id)
            .order_by(QuickReplyChip.slot)
        ).all()
        return [
            {"slot": r.slot, "label": r.label, "body": r.body, "transition": r.transition}
            for r in rows
        ]


def save_chip(
    user_id: int, slot: int, label: str, body: str, transition: str = ""
) -> None:
    if not 0 <= int(slot) < MAX_CHIPS:
        raise DialogMemoryError("Quick replies have five slots.")
    label = (label or "").strip()
    body = (body or "").strip()
    if not label or not body:
        raise DialogMemoryError("A quick reply needs a label and a body.")
    if len(label) > MAX_CHIP_LABEL or len(body) > MAX_CHIP_BODY:
        raise DialogMemoryError("The label or body is too long.")
    _ensure_tables()
    with SessionLocal() as db:
        row = db.scalar(
            select(QuickReplyChip).where(
                QuickReplyChip.user_id == user_id, QuickReplyChip.slot == int(slot)
            )
        )
        if row is None:
            row = QuickReplyChip(user_id=user_id, slot=int(slot))
            db.add(row)
        row.label = label
        row.body = body
        row.transition = (transition or "").strip()[:120]
        audit(db, user_id, "quick_reply_save", "quick_reply", str(slot), label)
        db.commit()


def delete_chip(user_id: int, slot: int) -> None:
    _ensure_tables()
    with SessionLocal() as db:
        row = db.scalar(
            select(QuickReplyChip).where(
                QuickReplyChip.user_id == user_id, QuickReplyChip.slot == int(slot)
            )
        )
        if row is not None:
            audit(db, user_id, "quick_reply_delete", "quick_reply", str(slot), row.label)
            db.delete(row)
            db.commit()
