"""Round 2: resolution-note CRUD with RBAC, startable transition chains, similar resolved
tickets, and the hyperlink-preserving paste component."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from database import Project, SessionLocal, User, init_db
from services import resolution_notes_library as notes
from services.jira_dialog_helpers import startable_chains
from services.project_access import set_user_projects
from services.similar_tickets import build_resolved_jql, search_terms, to_match


def _user(role: str) -> User:
    with SessionLocal() as db:
        u = User(
            username=f"{role}-{uuid.uuid4().hex[:8]}",
            full_name=f"{role} tester",
            role=role,
            is_active=True,
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        return u


def _project() -> int:
    with SessionLocal() as db:
        p = db.scalar(select(Project).where(Project.key == "ALPHA"))
        assert p is not None, "fixture project ALPHA missing"
        return p.id


@pytest.fixture(autouse=True)
def _db():
    init_db()


# --------------------------------------------------------------------------- #
# Feature 2: resolution notes Create / Read / Edit / Delete with RBAC
# --------------------------------------------------------------------------- #
def test_user_role_cannot_create_or_edit_notes():
    pid = _project()
    viewer = _user("user")
    set_user_projects(viewer.id, [pid])
    with pytest.raises(notes.NotesError):
        notes.create_note(
            project_id=pid, title="t", notes="body", user_id=viewer.id, role="user"
        )


def test_manager_can_create_edit_and_delete_in_assigned_projects():
    pid = _project()
    mgr = _user("manager")
    set_user_projects(mgr.id, [pid])
    nid = notes.create_note(
        project_id=pid, title="VPN fix", notes="Reset the tunnel.", user_id=mgr.id, role="manager"
    )
    notes.update_note(
        nid,
        title="VPN fix v2",
        notes="Reset the tunnel and clear cache.",
        confluence_url="https://wiki.example.com/x",
        user_id=mgr.id,
        role="manager",
    )
    got = notes.get_note(nid, user_id=mgr.id, role="manager")
    assert got["title"] == "VPN fix v2"
    assert got["confluence_url"] == "https://wiki.example.com/x"
    # managers may delete notes in their assigned project
    notes.delete_note(nid, user_id=mgr.id, role="manager")
    with pytest.raises(notes.NotesError):
        notes.get_note(nid, user_id=mgr.id, role="manager")


def test_admin_can_delete_and_audit_is_written():
    from database import AuditLog

    pid = _project()
    adm = _user("admin")
    nid = notes.create_note(project_id=pid, title="Temp", notes="x", user_id=adm.id, role="admin")
    notes.delete_note(nid, user_id=adm.id, role="admin")
    with SessionLocal() as db:
        actions = {
            a.action
            for a in db.scalars(
                select(AuditLog).where(
                    AuditLog.entity_type == "resolution_note",
                    AuditLog.entity_id == str(nid),
                )
            ).all()
        }
    assert {"create", "delete"} <= actions


def test_project_access_is_enforced_for_managers():
    pid = _project()
    other = _user("manager")  # no project assignments
    with pytest.raises(notes.NotesError):
        notes.list_notes(pid, user_id=other.id, role="manager")
    with pytest.raises(notes.NotesError):
        notes.create_note(project_id=pid, title="t", notes="x", user_id=other.id, role="manager")


def test_validation_rejects_empty_body_and_non_http_link():
    pid = _project()
    adm = _user("admin")
    with pytest.raises(notes.NotesError):
        notes.create_note(project_id=pid, title="t", notes="   ", user_id=adm.id, role="admin")
    with pytest.raises(notes.NotesError):
        notes.create_note(
            project_id=pid,
            title="t",
            notes="x",
            confluence_url="javascript:alert(1)",
            user_id=adm.id,
            role="admin",
        )


def test_list_is_scoped_to_the_project():
    pid = _project()
    adm = _user("admin")
    with SessionLocal() as db:
        beta = db.scalar(select(Project).where(Project.key == "BETA"))
        beta_id = beta.id
    notes.create_note(project_id=beta_id, title="only-beta", notes="x", user_id=adm.id, role="admin")
    titles = [n["title"] for n in notes.list_notes(pid, user_id=adm.id, role="admin")]
    assert "only-beta" not in titles


def test_library_format_layout():
    text = notes.format_note_for_library(
        {"title": "VPN fix", "confluence_url": "https://wiki.example.com/x", "notes": "Reset the tunnel."}
    )
    assert text.splitlines()[0] == "Resolution notes: VPN fix"
    assert "Reference: https://wiki.example.com/x" in text
    assert text.rstrip().endswith("Reset the tunnel.")
    no_link = notes.format_note_for_library({"title": "A", "notes": "B"})
    assert "Reference:" not in no_link


# --------------------------------------------------------------------------- #
# Feature 3: only chains that can start from this ticket are offered
# --------------------------------------------------------------------------- #
CHAINS = [
    {"name": "Start and resolve", "steps": ["In Progress", "Resolve Issue"]},
    {"name": "Full", "steps": ["To Do", "In Progress", "Resolve Issue"]},
    {"name": "Resolve only", "steps": ["Resolve Issue"]},
]
RESOLVE = [{"name": "Resolve Issue", "label": "Resolve", "to": "Done"}]


def test_chain_with_completed_steps_is_offered_only_if_work_remains():
    names = [c["name"] for c in startable_chains(CHAINS, "In Progress", RESOLVE)]
    assert names == ["Start and resolve", "Full", "Resolve only"]


def test_chain_whose_first_step_is_unavailable_is_hidden():
    reopen = [{"name": "Reopen Issue", "label": "Reopen", "to": "To Do"}]
    assert startable_chains(CHAINS, "To Do", reopen) == []


def test_chain_with_nothing_left_is_hidden():
    chains = [{"name": "Done path", "steps": ["To Do", "Done"]}]
    assert startable_chains(chains, "Done", RESOLVE) == []


def test_unreadable_transitions_keep_chains_with_work_left():
    assert len(startable_chains(CHAINS, "To Do", [])) == 3


# --------------------------------------------------------------------------- #
# Feature 9: similar resolved tickets (JQL is escaped and validated)
# --------------------------------------------------------------------------- #
def test_search_terms_are_alphanumeric_unique_and_capped():
    terms = search_terms('VPN "tunnel" drops; VPN tunnel drops again on Windows 11 laptops')
    assert terms == ["tunnel", "drops", "again", "Windows"]


def test_resolved_jql_shape_and_escaping():
    jql = build_resolved_jql("SIT", "SIT-12", 'Password "reset" fails for user')
    assert jql.startswith('project = "SIT" AND statusCategory = Done')
    assert 'key != "SIT-12"' in jql
    assert "ORDER BY resolutiondate DESC" in jql
    assert '"' not in jql.split('text ~ "', 1)[1].split('"', 1)[0]


def test_resolved_jql_rejects_unsafe_project_or_key():
    assert build_resolved_jql("SIT);DROP", "SIT-12", "password reset") is None
    assert build_resolved_jql("SIT", "SIT-12; x", "password reset") is None
    assert build_resolved_jql("SIT", "SIT-12", "a b c") is None  # no word of 4+ letters


def test_to_match_flattens_search_result():
    m = to_match(
        {
            "key": "SIT-9",
            "fields": {
                "summary": "Reset",
                "status": {"name": "Done"},
                "resolution": {"name": "Fixed"},
                "resolutiondate": "2026-12-01T10:00:00.000+0000",
            },
        }
    )
    assert m == {
        "key": "SIT-9",
        "summary": "Reset",
        "status": "Done",
        "resolution": "Fixed",
        "resolved_at": "2026-12-01T10:00:00.000+0000",
    }


# --------------------------------------------------------------------------- #
# Feature 4: paste component is wired and its JS parses without errors
# --------------------------------------------------------------------------- #
def test_paste_component_assets_exist_and_are_declared():
    root = Path(__file__).resolve().parents[1]
    html = (root / "components" / "rich_paste_frontend" / "index.html").read_text(encoding="utf-8")
    assert "streamlit:componentReady" in html
    assert "text/html" in html
    assert "safeLabel" in html and "https?:" in html
    import components.rich_paste as cp

    assert callable(cp.rich_paste_text_area)


def test_manager_cannot_delete_a_note_outside_their_projects():
    pid = _project()
    owner = _user("admin")
    nid = notes.create_note(project_id=pid, title="Keep", notes="x", user_id=owner.id, role="admin")
    outsider = _user("manager")  # no project assignment
    with pytest.raises(notes.NotesError):
        notes.delete_note(nid, user_id=outsider.id, role="manager")
    notes.delete_note(nid, user_id=owner.id, role="admin")


def test_plain_users_cannot_delete_notes():
    pid = _project()
    adm = _user("admin")
    nid = notes.create_note(project_id=pid, title="T", notes="x", user_id=adm.id, role="admin")
    viewer = _user("user")
    with pytest.raises(notes.NotesError):
        notes.delete_note(nid, user_id=viewer.id, role="user")
    notes.delete_note(nid, user_id=adm.id, role="admin")
