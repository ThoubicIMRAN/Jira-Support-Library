"""Who resolved each ticket. Used so only the resolving agent can record a satisfaction score.

Written by the post flow when a transition lands the ticket in a Done status category.
The latest resolver wins if the ticket is reopened and resolved again.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String, select
from sqlalchemy.orm import Mapped, mapped_column

from database import Base, SessionLocal, engine, utcnow, ensure_tables
from utils.errors import log_ignored


class TicketResolution(Base):
    __tablename__ = "ticket_resolutions"

    ticket_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_key: Mapped[str] = mapped_column(String(40), index=True, default="")
    resolved_by: Mapped[int] = mapped_column(Integer, index=True)
    resolved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


def _ensure_table() -> None:
    try:
        ensure_tables(TicketResolution)
    except Exception:  # noqa: BLE001
        log_ignored(__name__)


def record_resolution(user_id: int, ticket_key: str) -> None:
    _ensure_table()
    key = (ticket_key or "").strip().upper()[:64]
    project = key.split("-", 1)[0] if "-" in key else ""
    with SessionLocal() as db:
        row = db.get(TicketResolution, key)
        if row is None:
            row = TicketResolution(ticket_key=key, project_key=project, resolved_by=int(user_id))
            db.add(row)
        else:
            row.resolved_by = int(user_id)
            row.resolved_at = utcnow()
        db.commit()


def resolver_of(ticket_key: str) -> int | None:
    _ensure_table()
    with SessionLocal() as db:
        row = db.get(TicketResolution, (ticket_key or "").strip().upper()[:64])
        return int(row.resolved_by) if row else None


def resolved_by(user_id: int, *, limit: int = 50) -> list[dict[str, Any]]:
    """Tickets this agent resolved, most recent first."""
    _ensure_table()
    with SessionLocal() as db:
        rows = db.scalars(
            select(TicketResolution)
            .where(TicketResolution.resolved_by == int(user_id))
            .order_by(TicketResolution.resolved_at.desc())
            .limit(limit)
        ).all()
        return [{"ticket_key": r.ticket_key, "project_key": r.project_key} for r in rows]
