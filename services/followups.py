"""Check-ins after a resolve, and per-ticket reminder pauses ('don't remind').

A check-in is an agent's own reminder to look at a resolved ticket again (no Jira change).
A pause stops a ticket from being offered for reminders. Both are per user.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Boolean, Date, Integer, String, select
from sqlalchemy.orm import Mapped, mapped_column

from database import Base, SessionLocal, engine, ensure_tables
from services.waiting_queue import add_business_days
from utils.errors import log_ignored

CHECKIN_BUSINESS_DAYS = 3


class CheckIn(Base):
    __tablename__ = "ticket_checkins"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    ticket_key: Mapped[str] = mapped_column(String(64))
    due_on: Mapped[date] = mapped_column(Date)
    done: Mapped[bool] = mapped_column(Boolean, default=False)


class ReminderPause(Base):
    __tablename__ = "ticket_reminder_pauses"

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticket_key: Mapped[str] = mapped_column(String(64), primary_key=True)


def _ensure_tables() -> None:
    for model in (CheckIn, ReminderPause):
        try:
            ensure_tables(model)
        except Exception:  # noqa: BLE001
            log_ignored(__name__)


def schedule_checkin(user_id: int, ticket_key: str, *, today: date, holidays=()) -> date:
    _ensure_tables()
    due = add_business_days(today, CHECKIN_BUSINESS_DAYS, holidays=holidays)
    with SessionLocal() as db:
        db.add(CheckIn(user_id=user_id, ticket_key=ticket_key[:64], due_on=due, done=False))
        db.commit()
    return due


def due_checkins(user_id: int, today: date) -> list[dict[str, Any]]:
    _ensure_tables()
    with SessionLocal() as db:
        rows = db.scalars(
            select(CheckIn).where(CheckIn.user_id == user_id, CheckIn.done.is_(False)).order_by(CheckIn.due_on)
        ).all()
        return [
            {"id": r.id, "ticket_key": r.ticket_key, "due_on": r.due_on, "overdue": r.due_on < today}
            for r in rows
            if r.due_on <= today
        ]


def complete_checkin(user_id: int, checkin_id: int) -> None:
    _ensure_tables()
    with SessionLocal() as db:
        row = db.get(CheckIn, int(checkin_id))
        if row is not None and row.user_id == user_id:
            row.done = True
            db.commit()


def pause_reminders(user_id: int, ticket_key: str) -> None:
    _ensure_tables()
    with SessionLocal() as db:
        if db.get(ReminderPause, (user_id, ticket_key[:64])) is None:
            db.add(ReminderPause(user_id=user_id, ticket_key=ticket_key[:64]))
            db.commit()


def resume_reminders(user_id: int, ticket_key: str) -> None:
    _ensure_tables()
    with SessionLocal() as db:
        row = db.get(ReminderPause, (user_id, ticket_key[:64]))
        if row is not None:
            db.delete(row)
            db.commit()


def paused_tickets(user_id: int) -> set[str]:
    _ensure_tables()
    with SessionLocal() as db:
        return {
            r.ticket_key
            for r in db.scalars(select(ReminderPause).where(ReminderPause.user_id == user_id)).all()
        }
