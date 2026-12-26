"""Round 9: background sender (outbox), satisfaction sequence, stale escalation, the runner,
the admin settings layout and the sidebar markers. Jira and the clock are stubbed."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import config
from database import init_db
from services import outbox as ob
from services import outbox_worker as ow
from services import reminder_window as rw
from services import waiting_queue as wq

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    init_db()
    monkeypatch.setattr(rw, "in_window", lambda *a, **k: True)  # inside the window unless a test says otherwise


def _key() -> str:
    return f"OB{uuid.uuid4().hex[:6].upper()}-{uuid.uuid4().int % 900 + 1}"


def _uid() -> int:
    """A real user row: the audit log has a foreign key to users."""
    from database import SessionLocal, User

    with SessionLocal() as db:
        u = User(username=f"r9-{uuid.uuid4().hex[:8]}", full_name="Round nine", role="manager", is_active=True)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u.id


# ------------------------------------------------------------- queueing
def test_resolve_queues_a_first_request_now_and_a_reminder_for_the_next_business_day():
    key = _key()
    first = ob.enqueue_satisfaction(_uid(), key, now=NOW)
    assert first is not None
    pending = {r["kind"]: r for r in ob.due(NOW + timedelta(days=30)) if r["ticket_key"] == key}
    assert pending[ob.KIND_SAT_FIRST]["body"] == ob.TEMPLATES[ob.KIND_SAT_FIRST]
    second = pending[ob.KIND_SAT_REMINDER]
    assert second["not_before"].date().isoformat() == "2026-12-25"  # Friday after a Thursday resolve
    assert second["not_before"].hour == 9


def test_a_second_resolve_does_not_queue_duplicates():
    key = _key()
    uid = _uid()
    ob.enqueue_satisfaction(uid, key, now=NOW)
    assert ob.enqueue_satisfaction(uid, key, now=NOW) is None
    assert ob.enqueue(uid, key, ob.KIND_SAT_FIRST, "x") is None


def test_satisfaction_requests_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(config, "SATISFACTION_REQUESTS_ENABLED", False)
    assert ob.enqueue_satisfaction(_uid(), _key(), now=NOW) is None


def test_queued_message_can_be_cancelled_only_by_its_owner():
    owner, other = _uid(), _uid()
    mid = ob.enqueue(owner, _key(), ob.KIND_REMINDER, "Hello")
    assert ob.cancel(other, mid) is False
    assert ob.cancel(owner, mid) is True


# ------------------------------------------------------------- sender rules
def test_due_message_is_sent_once_with_an_idempotency_key():
    key = _key()
    uid = _uid()
    mid = ob.enqueue(uid, key, ob.KIND_SAT_FIRST, ob.TEMPLATES[ob.KIND_SAT_FIRST], not_before=NOW)
    seen = []
    counts = ow.run_once(NOW + timedelta(minutes=1), send=lambda item: seen.append(item["id"]),
                         responded=lambda i: False, paused=lambda i: False)
    assert counts["sent"] >= 1 and mid in seen
    again = []
    ow.run_once(NOW + timedelta(minutes=2), send=lambda item: again.append(item["id"]),
                responded=lambda i: False, paused=lambda i: False)
    assert mid not in again  # sent rows are never sent twice


def test_customer_messages_wait_for_the_reminder_window(monkeypatch):
    key = _key()
    mid = ob.enqueue(_uid(), key, ob.KIND_SAT_FIRST, "x", not_before=NOW)
    monkeypatch.setattr(rw, "in_window", lambda *a, **k: False)
    opens = NOW + timedelta(days=2)
    monkeypatch.setattr(rw, "next_window_start", lambda *a, **k: opens)
    sent = []
    counts = ow.run_once(NOW + timedelta(minutes=1), send=lambda i: sent.append(i["id"]),
                         responded=lambda i: False, paused=lambda i: False)
    assert mid not in sent and counts["deferred"] >= 1
    assert all(r["id"] != mid for r in ob.due(NOW + timedelta(minutes=2)))


def test_second_satisfaction_request_is_skipped_when_the_customer_already_answered():
    key = _key()
    uid = _uid()
    mid = ob.enqueue(uid, key, ob.KIND_SAT_REMINDER, ob.TEMPLATES[ob.KIND_SAT_REMINDER], not_before=NOW)
    sent = []
    ow.run_once(NOW + timedelta(minutes=1), send=lambda i: sent.append(i["id"]),
                responded=lambda i: True, paused=lambda i: False)
    assert mid not in sent
    assert all(r["id"] != mid for r in ob.due(NOW + timedelta(minutes=5)))


def test_reminder_is_skipped_for_a_paused_ticket():
    key = _key()
    uid = _uid()
    mid = ob.enqueue(uid, key, ob.KIND_REMINDER, "Please reply", not_before=NOW)
    sent = []
    ow.run_once(NOW + timedelta(minutes=1), send=lambda i: sent.append(i["id"]),
                responded=lambda i: False, paused=lambda i: True)
    assert mid not in sent


def test_a_failing_send_retries_then_is_marked_failed(monkeypatch):
    monkeypatch.setattr(config, "OUTBOX_MAX_ATTEMPTS", 2)
    monkeypatch.setattr(ow, "OUTBOX_MAX_ATTEMPTS", 2)
    key = _key()
    mid = ob.enqueue(_uid(), key, ob.KIND_ESCALATION, "Escalate", not_before=NOW, internal=True)

    def boom(item):
        raise RuntimeError("Jira timeout")

    ow.run_once(NOW + timedelta(minutes=1), send=boom, responded=lambda i: False, paused=lambda i: False)
    ow.run_once(NOW + timedelta(minutes=31), send=boom, responded=lambda i: False, paused=lambda i: False)
    final = [r for r in ob.due(NOW + timedelta(days=1)) if r["id"] == mid]
    assert final == []  # no longer pending: it failed after the second attempt


def test_sent_reminder_records_the_nudge_on_the_waiting_ticket():
    uid = _uid()
    key = _key()
    wq.set_waiting(uid, key, key.split("-")[0], ["Log"], today=datetime(2026, 12, 1).date())
    ob.enqueue(uid, key, ob.KIND_REMINDER, "Please send the log", not_before=NOW)
    ow.run_once(NOW + timedelta(minutes=1), send=lambda i: None, responded=lambda i: False, paused=lambda i: False)
    row = next(r for r in wq.list_waiting(uid) if r["ticket_key"] == key)
    assert row["nudge_count"] == 1


# ------------------------------------------------------- stale and resolve wiring
def test_stale_threshold_and_cap_are_configured():
    assert config.STALE_WAITING_DAYS == 7
    assert wq.NUDGE_CAP == 3


def test_resolve_hook_queues_satisfaction_in_the_post_flow():
    src = (ROOT / "services" / "jira_post_flow.py").read_text(encoding="utf-8")
    assert "outbox.enqueue_satisfaction(" in src


def test_worker_script_has_a_once_mode_and_a_single_loop():
    src = (ROOT / "scripts" / "run_outbox_worker.py").read_text(encoding="utf-8")
    assert "--once" in src and "run_once()" in src and "time.sleep" in src


def test_templates_have_placeholders_and_a_signature():
    for kind, text in ob.TEMPLATES.items():
        assert "@R" in text and "@NAME" in text, kind


# -------------------------------------------------------------- UI wiring
def test_admin_settings_follows_the_context_panel():
    src = (ROOT / "views" / "admin_settings.py").read_text(encoding="utf-8")
    assert "jsl-settings-head" in src and "ps.current(\"admin_settings\"" in src
    assert "st.radio(" not in src and "st.columns([1, 3.3]" not in src


def test_sidebar_collapse_is_hidden_on_desktop_and_shown_for_the_mobile_drawer():
    css = (ROOT / "assets" / "bookbase.css").read_text(encoding="utf-8")
    desktop, mobile = css.split("@media (max-width: 768px)", 1)
    assert 'stSidebarCollapseButton' in desktop and "display: none !important" in desktop
    assert 'stExpandSidebarButton' in mobile and "display: flex !important" in mobile
    from components import shortcuts

    assert "aria-current" in shortcuts._SCRIPT
    assert "MutationObserver" in shortcuts._SCRIPT
