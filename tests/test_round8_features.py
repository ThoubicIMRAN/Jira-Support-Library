"""Round 8: business-hours reminders, check-ins, reminder pauses, satisfaction backlog,
repeat-contact search, the resolution-note gate, and the L / P shortcuts."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from database import SessionLocal, User, init_db
from services import csat, followups, ticket_resolutions
from services import reminder_window as rw
from services import waiting_queue as wq

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _db():
    init_db()


def _user() -> User:
    with SessionLocal() as db:
        u = User(
            username=f"r8-{uuid.uuid4().hex[:8]}",
            full_name="Round eight",
            role="user",
            is_active=True,
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        return u


# ------------------------------------------------------------ business hours
def test_window_is_open_on_weekdays_between_the_hours_only():
    utc = timezone.utc
    assert rw.in_window(
        datetime(2026, 12, 24, 10, 0, tzinfo=utc), "UTC", 9, 17
    )  # Thursday 10:00
    assert not rw.in_window(datetime(2026, 12, 24, 8, 59, tzinfo=utc), "UTC", 9, 17)
    assert not rw.in_window(
        datetime(2026, 12, 24, 17, 0, tzinfo=utc), "UTC", 9, 17
    )  # end is exclusive
    assert not rw.in_window(
        datetime(2026, 12, 26, 10, 0, tzinfo=utc), "UTC", 9, 17
    )  # Saturday


def test_window_respects_the_configured_zone():
    # 10:00 UTC is 10:00 in London in December (GMT) and 05:00 in New York (EST)
    now = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)
    assert rw.in_window(now, "Europe/London", 9, 17)
    assert not rw.in_window(now, "America/New_York", 9, 17)


def test_next_window_skips_the_weekend():
    friday_evening = datetime(
        2026, 12, 25, 18, 0, tzinfo=timezone.utc
    )  # Christmas Day, a Friday
    opens = rw.next_window_start(friday_evening, "UTC", 9, 17)
    assert opens.weekday() == 0 and opens.hour == 9  # Monday 09:00


def test_unknown_zone_falls_back_to_utc():
    assert rw.in_window(
        datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc), "Not/AZone", 9, 17
    )


# ---------------------------------------------------------------- check-ins
def test_checkin_is_three_business_days_and_skips_holidays():
    u = _user()
    due = followups.schedule_checkin(u.id, "SIT-900", today=date(2026, 12, 24))  # Thu
    assert due == date(2026, 12, 29)  # Thu + 3 business days = Tue
    due2 = followups.schedule_checkin(
        u.id, "SIT-901", today=date(2026, 12, 24), holidays=[date(2026, 12, 28)]
    )
    assert due2 == date(2026, 12, 30)


def test_due_checkins_show_only_what_is_due_and_flag_overdue():
    u = _user()
    followups.schedule_checkin(u.id, "SIT-902", today=date(2026, 12, 1))  # due 4 Dec
    followups.schedule_checkin(u.id, "SIT-903", today=date(2026, 12, 24))  # due 29 Dec
    due = followups.due_checkins(u.id, date(2026, 12, 25))
    keys = [d["ticket_key"] for d in due]
    assert "SIT-902" in keys and "SIT-903" not in keys
    assert next(d for d in due if d["ticket_key"] == "SIT-902")["overdue"] is True


def test_completing_a_checkin_removes_it_and_is_private():
    a, b = _user(), _user()
    due = followups.schedule_checkin(a.id, "SIT-904", today=date(2026, 12, 1))
    item = followups.due_checkins(a.id, date(2026, 12, 25))[0]
    followups.complete_checkin(b.id, item["id"])  # another user cannot complete it
    assert followups.due_checkins(a.id, date(2026, 12, 25))
    followups.complete_checkin(a.id, item["id"])
    assert not followups.due_checkins(a.id, date(2026, 12, 25))


# ---------------------------------------------------------------- pauses
def test_paused_ticket_lands_in_the_paused_bucket_when_it_would_be_due():
    u = _user()
    wq.set_waiting(u.id, "SIT-905", "SIT", ["Log"], today=date(2026, 12, 1))
    followups.pause_reminders(u.id, "SIT-905")
    rows = wq.list_waiting(u.id)
    for r in rows:
        r["paused"] = r["ticket_key"] in followups.paused_tickets(u.id)
    row = next(r for r in rows if r["ticket_key"] == "SIT-905")
    row["next_nudge_on"] = "2026-12-01"  # already due
    assert wq.bucket_for(row, date(2026, 12, 25)) == "paused"
    followups.resume_reminders(u.id, "SIT-905")
    assert "SIT-905" not in followups.paused_tickets(u.id)


def test_pause_is_per_user():
    a, b = _user(), _user()
    followups.pause_reminders(a.id, "SIT-906")
    assert "SIT-906" not in followups.paused_tickets(b.id)


# -------------------------------------------------------- satisfaction backlog
def test_pending_scores_are_resolved_tickets_without_a_score():
    agent = _user()
    key_a, key_b = (
        f"P{uuid.uuid4().hex[:5].upper()}-1",
        f"P{uuid.uuid4().hex[:5].upper()}-2",
    )
    ticket_resolutions.record_resolution(agent.id, key_a)
    ticket_resolutions.record_resolution(agent.id, key_b)
    csat.record_csat(agent.id, key_a, key_a.split("-")[0], 5, "")
    pending = csat.pending_for(agent.id)
    assert key_b in pending and key_a not in pending


# ---------------------------------------------------------- repeat contacts
# ------------------------------------------------------ dialog and shortcut wiring
def test_closing_requires_a_resolution_note_by_default():
    from config import RESOLUTION_NOTE_REQUIRED

    assert RESOLUTION_NOTE_REQUIRED is True
    src = (ROOT / "views" / "jira_action_dialog.py").read_text(encoding="utf-8")
    assert "quality_missing" in src and "and not quality_missing" in src


def test_shortcuts_cover_load_post_and_ctrl_enter_without_regex():
    from components import shortcuts

    script = shortcuts._SCRIPT
    assert (
        '"Load"' in script and '"Post to Jira"' in script and '"Post to all"' in script
    )
    assert "!b.disabled" in script and "RegExp" not in script
    assert "typing(doc.activeElement)" in script  # letters never fire while typing


def test_digest_and_check_ins_are_wired_into_the_dashboard():
    src = (ROOT / "views" / "my_dashboard.py").read_text(encoding="utf-8")
    assert "waiting_panel.digest(user)" in src
    panel = (ROOT / "views" / "waiting_panel.py").read_text(encoding="utf-8")
    assert "def digest(" in panel and "def _checkins_section(" in panel
