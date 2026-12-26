"""Per-project holiday calendar and vacation notices.

Holidays feed the business-day rules for reminders (services/waiting_queue.py).
A vacation notice is a banner shown while a library's owner is away. It never adds any
comment to a ticket.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from database import Base, SessionLocal, engine, utcnow, ensure_tables
from services.audit_service import record as audit
from utils.errors import log_ignored

MAX_NOTICE = 400
MAX_HOLIDAY_NAME = 80


class CalendarError(ValueError):
    """Validation failure that is safe to show in the UI."""


class ProjectHoliday(Base):
    __tablename__ = "project_holidays"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_key: Mapped[str] = mapped_column(String(40), index=True)
    day: Mapped[date] = mapped_column(Date)
    name: Mapped[str] = mapped_column(String(MAX_HOLIDAY_NAME), default="")


class VacationNotice(Base):
    __tablename__ = "project_vacation_notices"

    project_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    text: Mapped[str] = mapped_column(Text, default="")
    starts: Mapped[date] = mapped_column(Date)
    ends: Mapped[date] = mapped_column(Date)
    updated_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


def _ensure_tables() -> None:
    for model in (ProjectHoliday, VacationNotice):
        try:
            ensure_tables(model)
        except Exception:  # noqa: BLE001
            log_ignored(__name__)


def _key(project_key: str) -> str:
    return (project_key or "").strip().upper()[:40]


# --------------------------------------------------------------------------- #
# Holidays
# --------------------------------------------------------------------------- #
def holiday_dates(project_key: str) -> list[date]:
    _ensure_tables()
    with SessionLocal() as db:
        rows = db.scalars(select(ProjectHoliday.day).where(ProjectHoliday.project_key == _key(project_key))).all()
        return list(rows)


def list_holidays(project_key: str) -> list[dict[str, Any]]:
    _ensure_tables()
    with SessionLocal() as db:
        rows = db.scalars(
            select(ProjectHoliday)
            .where(ProjectHoliday.project_key == _key(project_key))
            .order_by(ProjectHoliday.day)
        ).all()
        return [{"id": r.id, "day": r.day, "name": r.name} for r in rows]


def add_holiday(project_key: str, day: date, name: str, *, user_id: int) -> None:
    if not isinstance(day, date):
        raise CalendarError("Choose a date.")
    name = (name or "").strip()[:MAX_HOLIDAY_NAME] or "Holiday"
    _ensure_tables()
    with SessionLocal() as db:
        exists = db.scalar(
            select(ProjectHoliday.id).where(
                ProjectHoliday.project_key == _key(project_key), ProjectHoliday.day == day
            )
        )
        if exists:
            raise CalendarError("That date is already in the calendar.")
        db.add(ProjectHoliday(project_key=_key(project_key), day=day, name=name))
        audit(db, user_id, "holiday_add", "project", _key(project_key), day.isoformat())
        db.commit()


def remove_holiday(holiday_id: int, *, user_id: int) -> None:
    _ensure_tables()
    with SessionLocal() as db:
        row = db.get(ProjectHoliday, int(holiday_id))
        if row is None:
            return
        audit(db, user_id, "holiday_remove", "project", row.project_key, row.day.isoformat())
        db.delete(row)
        db.commit()


# --------------------------------------------------------------------------- #
# Vacation notice
# --------------------------------------------------------------------------- #
def set_notice(project_key: str, text: str, starts: date, ends: date, *, user_id: int) -> None:
    text = (text or "").strip()
    if not text:
        raise CalendarError("Write a short message for the banner.")
    if len(text) > MAX_NOTICE:
        raise CalendarError(f"Keep the message under {MAX_NOTICE} characters.")
    if ends < starts:
        raise CalendarError("The end date is before the start date.")
    _ensure_tables()
    with SessionLocal() as db:
        row = db.get(VacationNotice, _key(project_key))
        if row is None:
            row = VacationNotice(project_key=_key(project_key))
            db.add(row)
        row.text, row.starts, row.ends = text, starts, ends
        row.updated_by = user_id
        row.updated_at = utcnow()
        audit(db, user_id, "vacation_notice_set", "project", _key(project_key), f"{starts}..{ends}")
        db.commit()


def clear_notice(project_key: str, *, user_id: int) -> None:
    _ensure_tables()
    with SessionLocal() as db:
        row = db.get(VacationNotice, _key(project_key))
        if row is not None:
            audit(db, user_id, "vacation_notice_clear", "project", _key(project_key), "")
            db.delete(row)
            db.commit()


def get_notice(project_key: str) -> dict[str, Any] | None:
    _ensure_tables()
    with SessionLocal() as db:
        row = db.get(VacationNotice, _key(project_key))
        if row is None:
            return None
        return {"text": row.text, "starts": row.starts, "ends": row.ends}


def active_notice(project_key: str, today: date) -> dict[str, Any] | None:
    """The notice when ``today`` falls inside its window, otherwise None."""
    notice = get_notice(project_key)
    if notice and notice["starts"] <= today <= notice["ends"]:
        return notice
    return None
