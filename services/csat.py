"""Customer satisfaction scores with reason codes, for template improvement.

Only aggregates are shown to managers. Scores are recorded per ticket by the agent who
resolved it. Free text is not stored.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import DateTime, Integer, String, select
from sqlalchemy.orm import Mapped, mapped_column

from database import Base, SessionLocal, engine, utcnow, ensure_tables
from services.audit_service import record as audit
from utils.errors import log_ignored

REASONS = {
    "unclear": "Instructions were unclear",
    "slow": "Resolution was slow",
    "wrong_fix": "The fix did not solve the problem",
    "other": "Other",
}
LOW_SCORE = 2  # scores at or below this need a reason


class CsatError(ValueError):
    """Validation failure that is safe to show in the UI."""


class CsatScore(Base):
    __tablename__ = "csat_scores"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    ticket_key: Mapped[str] = mapped_column(String(64))
    project_key: Mapped[str] = mapped_column(String(40), index=True, default="")
    score: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(20), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


def _ensure_table() -> None:
    try:
        ensure_tables(CsatScore)
    except Exception:  # noqa: BLE001
        log_ignored(__name__)


def record_csat(user_id: int, ticket_key: str, project_key: str, score: int, reason: str = "") -> None:
    """Only the agent who resolved the ticket may record its satisfaction score."""
    from services.ticket_resolutions import resolver_of

    resolver = resolver_of(ticket_key)
    if resolver is None:
        raise CsatError("This ticket has no resolution recorded yet, so no score can be taken.")
    if resolver != int(user_id):
        raise CsatError("Only the agent who resolved this ticket can record its score.")
    if int(score) not in (1, 2, 3, 4, 5):
        raise CsatError("Score must be between 1 and 5.")
    reason = (reason or "").strip()
    if int(score) <= LOW_SCORE and reason not in REASONS:
        raise CsatError("Choose a reason for a low score.")
    if reason and reason not in REASONS:
        raise CsatError("Unknown reason code.")
    _ensure_table()
    with SessionLocal() as db:
        db.add(
            CsatScore(
                user_id=user_id,
                ticket_key=(ticket_key or "")[:64],
                project_key=(project_key or "").upper()[:40],
                score=int(score),
                reason=reason if int(score) <= LOW_SCORE else "",
            )
        )
        audit(db, user_id, "csat_record", "ticket", ticket_key, f"score={score}")
        db.commit()


def summary(project_key: str | None = None, *, days: int = 30, now: datetime | None = None) -> dict[str, Any]:
    """Average score, count, and low-score reasons for the last ``days`` days."""
    _ensure_table()
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    with SessionLocal() as db:
        stmt = select(CsatScore)
        if project_key:
            stmt = stmt.where(CsatScore.project_key == project_key.upper())
        rows = [r for r in db.scalars(stmt).all() if _aware(r.created_at) >= since]
    reasons: dict[str, int] = {code: 0 for code in REASONS}
    for r in rows:
        if r.reason in reasons:
            reasons[r.reason] += 1
    total = len(rows)
    avg = round(sum(r.score for r in rows) / total, 2) if total else None
    return {"count": total, "average": avg, "reasons": reasons}


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def pending_for(user_id: int) -> list[str]:
    """Tickets this agent resolved that still have no satisfaction score."""
    from services.ticket_resolutions import resolved_by

    scored = {
        r.ticket_key
        for r in _all_scores_by(user_id)
    }
    return [r["ticket_key"] for r in resolved_by(user_id) if r["ticket_key"] not in scored]


def _all_scores_by(user_id: int) -> list:
    _ensure_table()
    with SessionLocal() as db:
        return list(db.scalars(select(CsatScore).where(CsatScore.user_id == user_id)).all())


def has_score(ticket_key: str) -> bool:
    """True when any agent has recorded a score for this ticket."""
    _ensure_table()
    key = (ticket_key or "").upper()
    with SessionLocal() as db:
        return db.scalar(select(CsatScore.id).where(CsatScore.ticket_key == key).limit(1)) is not None
