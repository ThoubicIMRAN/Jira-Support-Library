"""Round 7: resolver-only satisfaction scores, resolver capture after a Done transition,
Service Desk waiting statuses, and Ctrl+Enter on the bulk comment."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

import services.jira_post_flow as flow
from config import JSM_WAITING_STATUSES
from database import SessionLocal, User, init_db
from services import csat, ticket_resolutions
from services import waiting_queue as wq


@pytest.fixture(autouse=True)
def _db():
    init_db()


def _user(role: str = "user") -> User:
    with SessionLocal() as db:
        u = User(username=f"r7-{uuid.uuid4().hex[:8]}", full_name="Round seven", role=role, is_active=True)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u


def _ticket() -> str:
    return f"R7{uuid.uuid4().hex[:6].upper()}-{uuid.uuid4().int % 900 + 1}"


# ------------------------------------------------------------ resolver only
def test_only_the_resolving_agent_can_record_a_score():
    resolver, other = _user(), _user()
    key = _ticket()
    ticket_resolutions.record_resolution(resolver.id, key)
    with pytest.raises(csat.CsatError):
        csat.record_csat(other.id, key, key.split("-")[0], 5, "")
    csat.record_csat(resolver.id, key, key.split("-")[0], 5, "")
    assert csat.summary(key.split("-")[0])["count"] >= 1


def test_no_resolution_means_no_score():
    agent = _user()
    key = _ticket()
    with pytest.raises(csat.CsatError):
        csat.record_csat(agent.id, key, key.split("-")[0], 4, "")


def test_latest_resolver_wins_when_a_ticket_is_resolved_again():
    first, second = _user(), _user()
    key = _ticket()
    ticket_resolutions.record_resolution(first.id, key)
    ticket_resolutions.record_resolution(second.id, key)
    assert ticket_resolutions.resolver_of(key) == second.id
    with pytest.raises(csat.CsatError):
        csat.record_csat(first.id, key, key.split("-")[0], 5, "")


def test_resolved_by_lists_only_that_agents_tickets():
    a, b = _user(), _user()
    ka, kb = _ticket(), _ticket()
    ticket_resolutions.record_resolution(a.id, ka)
    ticket_resolutions.record_resolution(b.id, kb)
    mine = [r["ticket_key"] for r in ticket_resolutions.resolved_by(a.id)]
    assert ka in mine and kb not in mine


# -------------------------------------------- resolver captured after a transition
def test_resolver_is_recorded_when_the_status_category_is_done(monkeypatch):
    agent = _user()
    key = _ticket()
    monkeypatch.setattr(flow.jira_service, "issue_status", lambda uid, k: ("Resolved", "done"))
    flow._record_resolver_if_done(agent.id, key)
    assert ticket_resolutions.resolver_of(key) == agent.id


def test_resolver_is_not_recorded_for_an_open_status(monkeypatch):
    agent = _user()
    key = _ticket()
    monkeypatch.setattr(flow.jira_service, "issue_status", lambda uid, k: ("In Progress", "indeterminate"))
    flow._record_resolver_if_done(agent.id, key)
    assert ticket_resolutions.resolver_of(key) is None


def test_a_failed_status_read_never_fails_the_post(monkeypatch):
    agent = _user()

    def boom(uid, k):
        raise RuntimeError("Jira unreachable")

    monkeypatch.setattr(flow.jira_service, "issue_status", boom)
    flow._record_resolver_if_done(agent.id, _ticket())  # must not raise


# ------------------------------------------------------- Service Desk waiting
def test_service_desk_waiting_statuses_are_configurable_with_a_default():
    assert "Waiting for customer" in JSM_WAITING_STATUSES


def test_a_service_desk_ticket_can_be_tracked_with_its_checklist():
    agent = _user()
    key = _ticket()
    wq.set_waiting(agent.id, key, key.split("-")[0], ["Application log", "Screenshot"])
    row = next(r for r in wq.list_waiting(agent.id) if r["ticket_key"] == key)
    assert row["requested"] == ["Application log", "Screenshot"]


# ---------------------------------------------------------- shortcut wiring
def test_ctrl_enter_targets_both_post_buttons_and_never_a_disabled_one():
    from components import shortcuts

    script = shortcuts._SCRIPT
    assert '"Post to Jira"' in script and '"Post to all"' in script
    assert "!b.disabled" in script
    assert "\\\\b" not in script  # no regex escaping left to go wrong


def test_bulk_dialog_submit_label_is_the_one_the_shortcut_expects():
    src = (Path(__file__).resolve().parents[1] / "views" / "bulk_jira.py").read_text(encoding="utf-8")
    assert '"Post to all"' in src
