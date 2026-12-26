"""Render every page through Streamlit's AppTest as admin and as a plain user."""

import pytest
from conftest import ADMIN_PASSWORD, PASSWORD
from sqlalchemy import select
from streamlit.testing.v1 import AppTest

from auth import hash_password
from database import Project, SessionLocal, User

PAGES = [
    "home",
    "project",
    "workspace",
    "profile",
    "settings",
    "notifications",
    "admin",
    "security",
    "ai",
    "admin_settings",
]
APP = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "app.py")


def _login(username, password):
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input[0].set_value(username)
    at.text_input[1].set_value(password)
    next(b for b in at.button if b.label == "Sign in").click()
    return at.run()


@pytest.fixture(scope="module")
def project_id():
    with SessionLocal() as db:
        a = db.scalar(select(User).where(User.username == "admin"))
        a.must_change_password = False
        if not db.scalar(select(User).where(User.username == "bob")):
            db.add(
                User(
                    username="bob",
                    full_name="Bob",
                    role="user",
                    password_hash=hash_password(PASSWORD),
                    must_change_password=False,
                )
            )
        db.commit()
        return db.scalar(select(Project.id).order_by(Project.id))


def test_login_screen_renders():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception and [t.label for t in at.text_input] == [
        "Email *",
        "Password *",
    ]


@pytest.mark.parametrize("who", [("admin", ADMIN_PASSWORD), ("bob", PASSWORD)])
def test_every_page_renders(who, project_id):
    at = _login(*who)
    for page in PAGES:
        at.session_state["page"], at.session_state["project_id"] = page, project_id
        at.run()
        assert not at.exception, (who[0], page, [e.value for e in at.exception])


def test_regular_user_cannot_open_admin_pages(project_id):
    at = _login("bob", PASSWORD)
    for page in ("admin", "security", "admin_settings"):
        at.session_state["page"] = page
        at.run()
        assert at.session_state["page"] == "home"


def test_signup_is_hidden_when_self_registration_is_off(monkeypatch):
    import views.login as login_view

    monkeypatch.setattr(login_view, "ALLOW_SELF_REGISTRATION", False)
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["mode"] = "signup"
    at.run()
    assert not at.exception
    assert any("Self-registration is turned off" in i.value for i in at.info)
    assert not [b for b in at.button if b.label == "Create account"]


def test_signup_creates_a_plain_user_when_enabled(monkeypatch):
    import views.login as login_view

    monkeypatch.setattr(login_view, "ALLOW_SELF_REGISTRATION", True)
    import uuid as _uuid

    # unique per run: the test database persists between runs, so a fixed address collides
    # Use a domain the configuration allows: the first OAUTH_ALLOWED_DOMAINS entry if set.
    from services.security_policy import OAUTH_ALLOWED_DOMAINS

    domain = OAUTH_ALLOWED_DOMAINS[0] if OAUTH_ALLOWED_DOMAINS else "example.com"
    new_email = f"new.person.{_uuid.uuid4().hex[:8]}@{domain}"
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["mode"] = "signup"
    at.run()
    assert not at.exception
    labels = [t.label for t in at.text_input]
    assert labels == ["Email *", "Full name *", "Password *", "Confirm password *"]
    for box, value in zip(at.text_input, [new_email, "New Person", PASSWORD, PASSWORD]):
        box.set_value(value)
    next(b for b in at.button if b.label == "Create account").click()
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    with SessionLocal() as db:
        created = db.scalar(select(User).where(User.email == new_email))
    # On failure, show the form's own messages so the cause is visible.
    messages = [e.value for e in at.error] + [w.value for w in at.warning]
    assert created is not None and created.role == "user", messages


# --------------------------------------------------------------------- My Dashboard
def _issues():
    from datetime import date, timedelta

    base = {"project_name": "Sites", "assignee": "Me", "priority": "High", "created": "", "updated": "2020-01-01T00:00:00.000+0000"}
    return [
        {**base, "key": "SIT-1", "summary": "Printer down", "status": "Open", "issuetype": "Incident",
         "project_key": "SIT", "duedate": "2020-01-01"},
        {**base, "key": "SIT-2", "summary": "New laptop", "status": "In Progress", "issuetype": "Task",
         "project_key": "SIT", "duedate": (date.today() + timedelta(days=1)).isoformat(), "priority": "Low"},
        {**base, "key": "OPS-3", "summary": "Unowned thing", "status": "Open", "issuetype": "Task",
         "project_key": "OPS", "duedate": None, "assignee": ""},
    ]


def _dashboard_at(monkeypatch, role="admin", issues=None, fail=None, view="My queue"):
    from services import jira_service as js

    calls = []

    def fake(user_id, *, max_results=100, include_unassigned=False):
        calls.append(include_unassigned)
        if fail:
            raise fail
        return issues if issues is not None else _issues()

    monkeypatch.setattr(js, "fetch_my_queue", fake)
    at = _login("admin", ADMIN_PASSWORD) if role == "admin" else _login("bob", PASSWORD)
    at.session_state["page"] = "dashboard"
    at.session_state["panel_view_dashboard"] = view  # views are chosen in the context panel
    at.run()
    return at, calls


def test_dashboard_shows_real_numbers_and_no_emoji(monkeypatch):
    import re

    at, _ = _dashboard_at(monkeypatch, view="Overview")
    assert not at.exception, [e.value for e in at.exception]
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Open issues"] == "3" and metrics["Overdue"] == "1" and metrics["Due soon"] == "1"
    assert metrics["Unassigned"] == "1" and metrics["Projects"] == "2"
    # the dashboard views are chosen in the context panel, not in tabs
    panel = [b.label for b in at.sidebar.button]
    assert all(any(label.startswith(v) for label in panel) for v in ("Overview", "My queue", "Unassigned", "Aging", "Waiting on customer"))
    assert not at.tabs
    emoji = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF]")
    page = at.main  # the sidebar logo is the brand mark, not dashboard content
    texts = [b.label for b in page.button] + [m.label for m in page.metric] + [m.value for m in page.markdown]
    assert not [t for t in texts if emoji.search(t)]


def test_dashboard_queue_all_prefills_the_next_jira_dialog(monkeypatch):
    at, _ = _dashboard_at(monkeypatch)
    at.button(key=f"mq_queue_all_{at.session_state['user_id']}").click().run()
    assert not at.exception
    assert set(at.session_state["mq_prefill_queue"]) == {"SIT-1", "SIT-2", "OPS-3"}
    assert at.session_state["mq_prefill_ticket"] == "OPS-3"


def test_dashboard_include_unassigned_is_passed_to_the_service(monkeypatch):
    at, calls = _dashboard_at(monkeypatch)
    at.toggle(key=f"mq_unassigned_{at.session_state['user_id']}").set_value(True).run()
    assert not at.exception and calls == [False, True]


def test_dashboard_failed_load_is_not_cached_as_empty(monkeypatch):
    from services import jira_service as js
    from services.jira_client import JiraError

    broken = {"on": True}

    def fake(user_id, *, max_results=100, include_unassigned=False):
        if broken["on"]:
            raise JiraError("Jira is down")
        return _issues()

    monkeypatch.setattr(js, "fetch_my_queue", fake)
    at = _login("admin", ADMIN_PASSWORD)
    at.session_state["page"] = "dashboard"
    at.run()
    assert not at.exception and any("Jira is down" in e.value for e in at.error)
    broken["on"] = False  # Jira recovers: the next visit must load again, not show a cached "empty"
    at.run()
    assert not at.exception and {m.label: m.value for m in at.metric}["Open issues"] == "3"


def test_dashboard_empty_state_button_opens_settings(monkeypatch):
    at, _ = _dashboard_at(monkeypatch, issues=[])
    assert not at.exception
    at.button(key=f"mq_goto_{at.session_state['user_id']}").click().run()
    assert at.session_state["page"] == "settings"


def test_raw_jira_payload_is_for_administrators_only(monkeypatch):
    admin, _ = _dashboard_at(monkeypatch)
    assert any("Raw issue payload" in e.label for e in admin.expander)
    user, _ = _dashboard_at(monkeypatch, role="user")
    assert not user.exception and not any("Raw issue payload" in e.label for e in user.expander)
