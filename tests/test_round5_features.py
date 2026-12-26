"""Round 5: holiday calendar, vacation notices, satisfaction scores, shortcuts and the
no-emoji rule for the interface."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from components.icons import NAMES, icon_name_for, svg
from database import SessionLocal, User, init_db
from services import csat, project_calendar, ticket_resolutions
from services import waiting_queue as wq

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _db():
    init_db()


def _user() -> User:
    with SessionLocal() as db:
        u = User(username=f"r5-{uuid.uuid4().hex[:8]}", full_name="Round five", role="manager", is_active=True)
        db.add(u)
        db.commit()
        db.refresh(u)
        return u


# ----------------------------------------------------------------- holidays
def test_holiday_is_skipped_when_scheduling_the_next_nudge():
    u = _user()
    key = f"H{uuid.uuid4().hex[:6].upper()}"
    project_calendar.add_holiday(key, date(2026, 12, 29), "Year break", user_id=u.id)
    wq.set_waiting(u.id, f"{key}-1", key, ["Log"], today=date(2026, 12, 25))
    row = next(r for r in wq.list_waiting(u.id) if r["ticket_key"] == f"{key}-1")
    # Fri 25 Dec + 2 business days would be Tue 29 Dec; the holiday pushes it to Wed 30 Dec.
    assert row["next_nudge_on"] == "2026-12-30"


def test_duplicate_holiday_and_missing_date_are_rejected():
    u = _user()
    key = f"D{uuid.uuid4().hex[:6].upper()}"
    project_calendar.add_holiday(key, date(2026, 5, 1), "Labour day", user_id=u.id)
    with pytest.raises(project_calendar.CalendarError):
        project_calendar.add_holiday(key, date(2026, 5, 1), "Again", user_id=u.id)
    with pytest.raises(project_calendar.CalendarError):
        project_calendar.add_holiday(key, None, "No date", user_id=u.id)


def test_holiday_removal_is_scoped_to_its_row():
    u = _user()
    key = f"R{uuid.uuid4().hex[:6].upper()}"
    project_calendar.add_holiday(key, date(2026, 6, 1), "A", user_id=u.id)
    project_calendar.add_holiday(key, date(2026, 6, 2), "B", user_id=u.id)
    first = project_calendar.list_holidays(key)[0]
    project_calendar.remove_holiday(first["id"], user_id=u.id)
    assert [h["name"] for h in project_calendar.list_holidays(key)] == ["B"]


# ------------------------------------------------------------ vacation notice
def test_vacation_notice_shows_only_inside_its_window():
    u = _user()
    key = f"V{uuid.uuid4().hex[:6].upper()}"
    start, end = date(2026, 7, 1), date(2026, 7, 14)
    project_calendar.set_notice(key, "Back on 15 July. Urgent items: Ops on-call.", start, end, user_id=u.id)
    assert project_calendar.active_notice(key, date(2026, 6, 30)) is None
    assert project_calendar.active_notice(key, date(2026, 7, 7)) is not None
    assert project_calendar.active_notice(key, date(2026, 7, 15)) is None


def test_vacation_notice_validation():
    u = _user()
    key = f"W{uuid.uuid4().hex[:6].upper()}"
    with pytest.raises(project_calendar.CalendarError):
        project_calendar.set_notice(key, "   ", date(2026, 7, 1), date(2026, 7, 2), user_id=u.id)
    with pytest.raises(project_calendar.CalendarError):
        project_calendar.set_notice(key, "Away", date(2026, 7, 5), date(2026, 7, 2), user_id=u.id)
    with pytest.raises(project_calendar.CalendarError):
        project_calendar.set_notice(key, "x" * (project_calendar.MAX_NOTICE + 1), date(2026, 7, 1), date(2026, 7, 2), user_id=u.id)


def test_vacation_notice_never_touches_tickets():
    # The notice is informational: the module must not call Jira or write comments.
    src = (ROOT / "services" / "project_calendar.py").read_text(encoding="utf-8")
    assert "jira" not in src.lower()


# ------------------------------------------------------------ satisfaction
def test_low_score_requires_a_reason_and_high_score_does_not():
    u = _user()
    for t in ("SIT-1", "SIT-2", "SIT-3"):
        ticket_resolutions.record_resolution(u.id, t)
    with pytest.raises(csat.CsatError):
        csat.record_csat(u.id, "SIT-1", "SIT", 2, "")
    with pytest.raises(csat.CsatError):
        csat.record_csat(u.id, "SIT-1", "SIT", 2, "bad-code")
    csat.record_csat(u.id, "SIT-1", "SIT", 5, "")
    csat.record_csat(u.id, "SIT-2", "SIT", 1, "unclear")
    with pytest.raises(csat.CsatError):
        csat.record_csat(u.id, "SIT-3", "SIT", 9, "")


def test_summary_counts_reasons_and_respects_the_window():
    u = _user()
    key = f"S{uuid.uuid4().hex[:6].upper()}"
    ticket_resolutions.record_resolution(u.id, f"{key}-1")
    ticket_resolutions.record_resolution(u.id, f"{key}-2")
    csat.record_csat(u.id, f"{key}-1", key, 1, "slow")
    csat.record_csat(u.id, f"{key}-2", key, 4, "")
    out = csat.summary(key)
    assert out["count"] == 2
    assert out["reasons"]["slow"] == 1
    assert out["average"] == 2.5
    later = datetime.now(UTC) + timedelta(days=60)
    assert csat.summary(key, now=later)["count"] == 0


# ---------------------------------------------------------------- icons
def test_icons_are_inline_svg_and_unknown_names_render_nothing():
    html = svg("folder", size=20, color="#2563eb")
    assert html.startswith("<svg") and 'width="20"' in html
    assert 'stroke="currentColor"' in html and 'style="color:#2563eb"' in html
    assert svg("does-not-exist") == ""
    assert icon_name_for("📚") == "book"
    assert icon_name_for("unknown-value") == "folder"


def test_every_registered_icon_renders_a_path_or_group():
    for name in NAMES:
        out = svg(name)
        assert "<svg" in out and ("<path" in out or "<circle" in out or "<rect" in out), name


# ---------------------------------------------------------- no emoji rule
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u2B55\u23E9-\u23FA\u29C9\uFE0F]")
UI_DIRS = ["views", "services", "components", "utils"]


def test_no_emoji_in_interface_source():
    """The interface uses SVG and Material icons. Emoji are not allowed in UI source.

    components/icons.py keeps a legacy map from old emoji to icon names; it is data, not UI.
    """
    offenders: list[str] = []
    files = [p for d in UI_DIRS for p in (ROOT / d).rglob("*.py")]
    files += [ROOT / "app.py", ROOT / "database.py", ROOT / "email_service.py", ROOT / "seed_data.py"]
    for path in files:
        if path.name == "icons.py" and path.parent.name == "components":
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if EMOJI.search(line):
                offenders.append(f"{path.relative_to(ROOT)}:{i}")
    assert not offenders, offenders[:20]


def test_shortcut_script_is_attached_on_every_page():
    src = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "install_shortcuts()" in src
    script = (ROOT / "components" / "shortcuts.py").read_text(encoding="utf-8")
    assert "disabled" in script  # a disabled Post button is never clicked
