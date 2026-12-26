"""Round 4: same-as-last-ticket memory and per-user quick-reply chips."""

from __future__ import annotations

import uuid

import pytest

from database import SessionLocal, User, init_db
from services import dialog_memory as memory
from tests.test_jira_post_flow import LIVE, _dialog_at, uid  # noqa: F401 - shared harness and fixture


@pytest.fixture(autouse=True)
def _db():
    init_db()


def _user() -> User:
    with SessionLocal() as db:
        u = User(username=f"dm-{uuid.uuid4().hex[:8]}", full_name="Memory tester", role="user", is_active=True)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u


def test_time_pattern_keeps_only_time_values():
    assert memory.clean_time_pattern("15m") == "15m"
    assert memory.clean_time_pattern(" 1h 30m ") == "1h 30m"
    assert memory.clean_time_pattern("1.5h") == "1.5h"
    assert memory.clean_time_pattern("Customer name: Asha") == ""
    assert memory.clean_time_pattern("") == ""
    assert memory.clean_time_pattern("9" * 25) == ""


def test_remember_post_keeps_visibility_and_time_only():
    u = _user()
    memory.remember_post(u.id, "SIT-300", "internal", "20m")
    got = memory.last_settings(u.id)
    assert got == {"ticket_key": "SIT-300", "visibility": "internal", "time_pattern": "20m"}


def test_unknown_visibility_falls_back_to_customer():
    u = _user()
    memory.remember_post(u.id, "SIT-301", "public-ish", "")
    assert memory.last_settings(u.id)["visibility"] == "customer"


def test_last_settings_are_private_per_user():
    a, b = _user(), _user()
    memory.remember_post(a.id, "SIT-302", "internal", "5m")
    assert memory.last_settings(b.id) is None


def test_no_customer_content_is_stored_with_settings():
    u = _user()
    memory.remember_post(u.id, "SIT-303", "customer", "10m")
    row = memory.last_settings(u.id)
    assert set(row) == {"ticket_key", "visibility", "time_pattern"}


def test_chips_save_list_replace_and_delete():
    u = _user()
    memory.save_chip(u.id, 0, "ACK", "Hello @R,\n\nWe have received this.", "In Progress")
    memory.save_chip(u.id, 1, "Waiting", "Could you share the log file?")
    chips = memory.list_chips(u.id)
    assert [c["label"] for c in chips] == ["ACK", "Waiting"]
    assert chips[0]["transition"] == "In Progress"

    memory.save_chip(u.id, 0, "ACK v2", "Updated body")
    assert memory.list_chips(u.id)[0]["label"] == "ACK v2"

    memory.delete_chip(u.id, 1)
    assert [c["slot"] for c in memory.list_chips(u.id)] == [0]


def test_chip_validation():
    u = _user()
    with pytest.raises(memory.DialogMemoryError):
        memory.save_chip(u.id, memory.MAX_CHIPS, "x", "y")  # out of range
    with pytest.raises(memory.DialogMemoryError):
        memory.save_chip(u.id, 0, "", "body")
    with pytest.raises(memory.DialogMemoryError):
        memory.save_chip(u.id, 0, "label", "")
    with pytest.raises(memory.DialogMemoryError):
        memory.save_chip(u.id, 0, "x" * (memory.MAX_CHIP_LABEL + 1), "body")
    with pytest.raises(memory.DialogMemoryError):
        memory.save_chip(u.id, 0, "ok", "b" * (memory.MAX_CHIP_BODY + 1))


def test_chips_are_private_per_user():
    a, b = _user(), _user()
    memory.save_chip(a.id, 0, "Mine", "Body")
    assert memory.list_chips(b.id) == []


def test_dialog_wires_memory_without_in_dialog_rerun():
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "views" / "jira_action_dialog.py").read_text(encoding="utf-8")
    assert "memory.remember_post(" in src
    assert "on_click=_apply_last_settings" in src
    assert "on_click=_apply_chip" not in src  # quick replies were removed from the dialog


# --------------------------------------------------------------------------- #
# End to end through the real dialog (AppTest, Jira calls stubbed)
# --------------------------------------------------------------------------- #
