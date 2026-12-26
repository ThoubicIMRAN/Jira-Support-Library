"""Round 3: waiting-on-customer rules and storage, ADF comment text, and page wiring."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from database import SessionLocal, User, init_db
from services import waiting_queue as wq
from services.adf_text import adf_to_text, comment_text


@pytest.fixture(autouse=True)
def _db():
    init_db()


def _user() -> User:
    with SessionLocal() as db:
        u = User(username=f"wt-{uuid.uuid4().hex[:8]}", full_name="Waiting tester", role="user", is_active=True)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u


# ---------------------------------------------------------------- business days
def test_business_days_skip_weekends():
    friday = date(2026, 12, 25)  # a Friday
    assert wq.add_business_days(friday, 2) == date(2026, 12, 29)  # Tue, skipping Sat/Sun


def test_business_days_skip_holidays():
    monday = date(2026, 12, 28)
    assert wq.add_business_days(monday, 1, holidays=[date(2026, 12, 29)]) == date(2026, 12, 30)


# ----------------------------------------------------------------------- rules
def _row(**kw):
    base = {
        "customer_replied_at": None,
        "nudge_count": 0,
        "next_nudge_on": None,
        "waiting_since": datetime(2026, 12, 20, tzinfo=timezone.utc),
    }
    base.update(kw)
    return base


def test_reply_beats_every_other_bucket():
    assert wq.bucket_for(_row(customer_replied_at="2026-12-22T09:00:00Z", nudge_count=3), date(2026, 12, 24)) == "reply"


def test_nudge_cap_moves_ticket_to_propose_close():
    assert wq.bucket_for(_row(nudge_count=wq.NUDGE_CAP), date(2026, 12, 24)) == "propose_close"


def test_reminder_due_and_aged_buckets():
    assert wq.bucket_for(_row(next_nudge_on="2026-12-24"), date(2026, 12, 24)) == "reminder_due"
    assert wq.bucket_for(_row(), date(2026, 12, 24)) == "aged"  # 4 days waiting
    assert wq.bucket_for(_row(waiting_since=datetime(2026, 12, 23, tzinfo=timezone.utc)), date(2026, 12, 24)) == "waiting"


def test_bucketize_keeps_every_row_once():
    rows = [_row(), _row(nudge_count=3), _row(customer_replied_at="x")]
    out = wq.bucketize(rows, date(2026, 12, 24))
    assert sum(len(v) for v in out.values()) == 3


def test_outstanding_and_reminder_draft():
    assert wq.outstanding(["Log", "Screenshot"], ["Log"]) == ["Screenshot"]
    draft = wq.reminder_draft(1, ["Log file"])
    assert "- Log file" in draft and "@R" in draft
    assert "close this request" in wq.reminder_draft(3, ["Log file"])


def test_clean_items_trims_dedupes_and_caps():
    items = wq.clean_items(["  Log ", "Log", "", "Screenshot"] + [f"x{i}" for i in range(50)])
    assert items[:2] == ["Log", "Screenshot"]
    assert len(items) == wq.MAX_ITEMS


# ------------------------------------------------------------- reply detection
ME = "acct-me"


def test_customer_comment_after_waiting_counts_as_reply():
    comments = [
        {"author_id": ME, "created": "2026-12-21T09:00:00.000+0000", "public": True},
        {"author_id": "acct-cust", "created": "2026-12-22T10:00:00.000+0000", "public": True},
    ]
    assert wq.new_customer_reply(comments, since_iso="2026-12-21T12:00:00+00:00", my_account_id=ME) == "2026-12-22T10:00:00.000+0000"


def test_my_own_and_internal_comments_are_not_replies():
    comments = [
        {"author_id": ME, "created": "2026-12-22T10:00:00.000+0000", "public": True},
        {"author_id": "acct-agent", "created": "2026-12-22T11:00:00.000+0000", "public": False},
    ]
    assert wq.new_customer_reply(comments, since_iso="2026-12-21T12:00:00+00:00", my_account_id=ME) is None


def test_comment_before_waiting_started_is_ignored():
    comments = [{"author_id": "acct-cust", "created": "2026-12-20T10:00:00.000+0000", "public": True}]
    assert wq.new_customer_reply(comments, since_iso="2026-12-21T12:00:00+00:00", my_account_id=ME) is None


# ------------------------------------------------------------- persistence
def test_set_waiting_checklist_park_nudge_and_clear():
    u = _user()
    wq.set_waiting(u.id, "SIT-101", "SIT", ["Log file", "Screenshot", "User ID"], today=date(2026, 12, 24))
    row = next(r for r in wq.list_waiting(u.id) if r["ticket_key"] == "SIT-101")
    assert row["requested"] == ["Log file", "Screenshot", "User ID"]
    assert row["next_nudge_on"] == "2026-12-28"  # +2 business days from Thu 24 Dec

    wq.set_checked(u.id, "SIT-101", ["Log file"])
    wq.park_note(u.id, "SIT-101", "Customer will send the screenshot tomorrow")
    row = next(r for r in wq.list_waiting(u.id) if r["ticket_key"] == "SIT-101")
    assert row["checked"] == ["Log file"]
    assert "tomorrow" in row["parked_note"]

    assert wq.record_nudge(u.id, "SIT-101", today=date(2026, 12, 28)) == 1
    for _ in range(wq.NUDGE_CAP - 1):
        wq.record_nudge(u.id, "SIT-101", today=date(2026, 12, 28))
    row = next(r for r in wq.list_waiting(u.id) if r["ticket_key"] == "SIT-101")
    assert row["nudge_count"] == wq.NUDGE_CAP and row["next_nudge_on"] is None

    wq.clear_waiting(u.id, "SIT-101")
    assert not any(r["ticket_key"] == "SIT-101" for r in wq.list_waiting(u.id))


def test_set_waiting_requires_an_item():
    u = _user()
    with pytest.raises(ValueError):
        wq.set_waiting(u.id, "SIT-102", "SIT", ["   "])


def test_waiting_state_is_private_to_the_user():
    a, b = _user(), _user()
    wq.set_waiting(a.id, "SIT-103", "SIT", ["Log"])
    assert not any(r["ticket_key"] == "SIT-103" for r in wq.list_waiting(b.id))


def test_mark_replied_is_recorded_once():
    u = _user()
    wq.set_waiting(u.id, "SIT-104", "SIT", ["Log"])
    wq.mark_replied(u.id, "SIT-104", "2026-12-25T08:00:00.000+0000")
    wq.mark_replied(u.id, "SIT-104", "2026-12-26T08:00:00.000+0000")
    row = next(r for r in wq.list_waiting(u.id) if r["ticket_key"] == "SIT-104")
    assert row["customer_replied_at"] == "2026-12-25T08:00:00.000+0000"


# --------------------------------------------------------------- ADF text
def test_adf_paragraphs_lists_mentions_and_breaks():
    doc = {
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "Hello "}, {"type": "mention", "attrs": {"text": "@Asha"}}]},
            {"type": "paragraph", "content": [{"type": "text", "text": "Line one"}, {"type": "hardBreak"}, {"type": "text", "text": "Line two"}]},
            {"type": "bulletList", "content": [{"type": "listItem", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Item"}]}]}]},
        ],
    }
    text = comment_text(doc)
    assert "Hello @Asha" in text
    assert "Line one\nLine two" in text
    assert "Item" in text


def test_plain_string_bodies_pass_through():
    assert comment_text("Already plain text") == "Already plain text"
    assert adf_to_text(None) == ""


def test_waiting_tab_is_wired_into_my_dashboard():
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "views" / "my_dashboard.py").read_text(encoding="utf-8")
    assert '"Waiting on customer"' in src and "waiting_panel.render" in src


def test_bookbase_stylesheet_is_loaded_after_tokens():
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    assert src.index("_inject_tokens(DEFAULTS)") < src.index("bookbase.css")
