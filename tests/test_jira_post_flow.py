"""Jira dialog actions: idempotent comments, retry-safe steps, safe errors, file checks."""

import types

import pytest
from conftest import PASSWORD
from sqlalchemy import select

from database import AuditLog, SessionLocal, User
from services import jira_post_flow as flow
from services import jira_service as js
from services.jira_client import JiraError


class FakeClient:
    """Records calls; ``fail`` maps a method name to an exception to raise (once if listed in ``once``)."""

    def __init__(self, fail=None, once=()):
        self.calls, self.fail, self.once = [], fail or {}, set(once)

    def _go(self, name, *args, **kw):
        self.calls.append((name, args, kw))
        exc = self.fail.get(name)
        if exc is not None:
            if name in self.once:
                self.fail.pop(name)
            raise exc
        return {}

    def add_comment(self, key, body, *a, **k):
        return self._go("add_comment", key, body, **k)

    def add_watcher(self, key, ident):
        return self._go("add_watcher", key, ident)

    def add_attachment(self, key, name, data, mime=None):
        return self._go("add_attachment", key, name)

    def add_worklog(self, key, **k):
        return self._go("add_worklog", key, **k)

    def do_transition(self, key, tid):
        return self._go("do_transition", key, tid)

    def list_transitions(self, key):
        return [
            {"id": "11", "name": "To Do"},
            {"id": "21", "name": "Doing"},
            {"id": "31", "name": "Done"},
        ]

    def names(self):
        return [c[0] for c in self.calls]


@pytest.fixture
def uid():
    from auth import hash_password

    with SessionLocal() as db:
        row = db.scalar(select(User).where(User.username == "flow_user"))
        if not row:
            row = User(
                username="flow_user",
                full_name="Flow",
                role="user",
                password_hash=hash_password(PASSWORD),
                must_change_password=False,
            )
            db.add(row)
            db.commit()
            db.refresh(row)
        return row.id


def _use(monkeypatch, client):
    monkeypatch.setattr(js, "get_client_for_user", lambda user_id: client)
    js._RECENT_COMMENTS.clear()


def _run(uid, done, **kw):
    base = {"comment": "Hello", "internal": False, "idempotency_key": "k1", "done": done}
    base.update(kw)
    return flow.run_post_steps(uid, "PROJ-1", **base)


# --------------------------------------------------------------------- add_comment idempotency
def test_add_comment_accepts_an_idempotency_key_and_posts_once(uid, monkeypatch):
    client = FakeClient()
    _use(monkeypatch, client)
    assert js.add_comment(uid, "PROJ-1", "Hi", idempotency_key="abc") is True
    assert (
        js.add_comment(uid, "PROJ-1", "Hi", idempotency_key="abc") is False
    )  # duplicate click
    assert client.names().count("add_comment") == 1
    assert (
        js.add_comment(uid, "PROJ-1", "Hi", idempotency_key="other") is True
    )  # new key posts


def test_a_failed_comment_can_be_retried_with_the_same_key(uid, monkeypatch):
    client = FakeClient(fail={"add_comment": JiraError("boom")}, once={"add_comment"})
    _use(monkeypatch, client)
    with pytest.raises(JiraError):
        js.add_comment(uid, "PROJ-1", "Hi", idempotency_key="retry")
    assert (
        js.add_comment(uid, "PROJ-1", "Hi", idempotency_key="retry") is True
    )  # key was not burned
    assert client.names().count("add_comment") == 2


def test_comment_without_key_is_never_deduplicated(uid, monkeypatch):
    client = FakeClient()
    _use(monkeypatch, client)
    js.add_comment(uid, "PROJ-1", "same")
    js.add_comment(uid, "PROJ-1", "same")
    assert client.names().count("add_comment") == 2


# --------------------------------------------------------------------- step runner
def test_all_steps_run_in_a_fixed_order(uid, monkeypatch):
    client = FakeClient()
    _use(monkeypatch, client)
    out = _run(
        uid,
        set(),
        watchers=["a.rao", "@b.lee"],
        files=[("a.png", b"\x89PNG\r\n\x1a\n" + b"0" * 20, "image/png")],
        time_raw="15m",
        chain=[("11", "To Do"), ("21", "Doing")],
    )
    assert out.ok and not out.errors
    assert client.names() == [
        "add_comment",
        "add_watcher",
        "add_watcher",
        "add_attachment",
        "add_worklog",
        "do_transition",
        "do_transition",
    ]


def test_partial_failure_retry_does_not_repeat_finished_steps(uid, monkeypatch):
    client = FakeClient(
        fail={"add_worklog": JiraError("Time tracking is disabled")},
        once={"add_worklog"},
    )
    _use(monkeypatch, client)
    done = set()
    first = _run(uid, done, time_raw="15m", chain=[("11", "To Do")])
    assert (
        any("Time" in e for e in first.errors)
        and "comment" in done
        and "time" not in done
    )
    second = _run(uid, done, time_raw="15m", chain=[("11", "To Do")])
    assert not second.errors
    assert client.names().count("add_comment") == 1  # no second comment
    assert client.names().count("add_worklog") == 2  # only the failed step retried
    assert client.names().count("do_transition") == 1  # transition ran once, not twice


def test_status_chain_stops_at_the_first_failure_and_resumes_there(uid, monkeypatch):
    client = FakeClient(
        fail={"do_transition": JiraError("not allowed")}, once={"do_transition"}
    )
    _use(monkeypatch, client)
    done = set()
    chain = [("11", "To Do"), ("21", "Doing"), ("31", "Done")]
    first = _run(uid, done, chain=chain)
    assert (
        len(first.errors) == 1 and client.names().count("do_transition") == 1
    )  # stopped at step 1
    second = _run(uid, done, chain=chain)
    assert not second.errors
    assert (
        client.names().count("do_transition") == 4
    )  # 1 failed + 3 successful, none repeated
    assert {"transition:0:11", "transition:1:21", "transition:2:31"} <= done


def test_unexpected_errors_never_leak_internal_details(uid, monkeypatch):
    client = FakeClient(
        fail={"add_comment": RuntimeError("secret https://jira.corp.example token=abc")}
    )
    _use(monkeypatch, client)
    out = _run(uid, set())
    joined = " ".join(out.errors)
    assert out.errors and "secret" not in joined and "token=abc" not in joined


def test_jira_validation_messages_are_shown_to_the_user(uid, monkeypatch):
    client = FakeClient(
        fail={"add_comment": JiraError("Jira API 403: no permission to comment")}
    )
    _use(monkeypatch, client)
    out = _run(uid, set())
    assert any("403" in e for e in out.errors)


# --------------------------------------------------------------------- resolution notes
def test_draft_resolution_notes_honours_use_ai(monkeypatch):
    from services import ai_service
    from services import resolution_notes_service as rn

    monkeypatch.setattr(
        rn,
        "fetch_page_for_user",
        lambda uid, url: {
            "title": "VPN fix",
            "excerpt": "Reset the profile.",
            "link": "https://wiki.example/x",
        },
    )

    def boom():
        raise AssertionError("AI must not be contacted when use_ai=False")

    monkeypatch.setattr(ai_service, "ollama_available", boom)
    text = rn.draft_resolution_notes(
        user_id=1,
        confluence_url="https://wiki.example/x",
        ticket_key="PROJ-1",
        ticket_summary="VPN",
        use_ai=False,
    )
    assert "https://wiki.example/x" in text


# --------------------------------------------------------------------- dialog helpers
def _upload(name, data, mime):
    return types.SimpleNamespace(name=name, type=mime, getvalue=lambda: data)


def test_prepare_files_accepts_good_files_and_reports_bad_ones():
    from views.jira_action_dialog import _prepare_files

    files, problems = _prepare_files(
        [
            _upload("ok.png", b"x" * 10, "image/png"),
            _upload("bad.exe", b"MZ", "application/x-msdownload"),
            _upload("big.pdf", b"x" * (11 * 1024 * 1024), "application/pdf"),
        ],
        "",
        "PROJ-1",
    )
    assert [f[0] for f in files] == ["ok.png"]
    assert (
        len(problems) == 2
        and any("exe" in p for p in problems)
        and any("larger" in p for p in problems)
    )


def test_prepare_files_rejects_non_image_paste():
    from views.jira_action_dialog import _prepare_files

    assert _prepare_files([], "data:image/svg+xml;base64,AAAA", "PROJ-1")[1]
    assert _prepare_files([], "data:image/png;base64,@@not-base64@@", "PROJ-1")[1]


def test_dialog_has_no_bulk_posting_and_never_calls_rerun():
    import ast
    from pathlib import Path

    src = (
        Path(__file__).resolve().parents[1] / "views" / "jira_action_dialog.py"
    ).read_text(encoding="utf-8")
    assert "bulk" not in src.lower(), (
        "bulk posting belongs on the project page, not in the single-ticket dialog"
    )
    reruns = [
        n.lineno
        for n in ast.walk(ast.parse(src))
        if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "rerun"
    ]
    assert not reruns, f"st.rerun() inside a dialog closes it (lines {reruns})"
    assert 'width="medium"' in src


def test_failed_steps_are_reported_as_errors_not_results(uid, monkeypatch):
    # Icons were removed from step messages (no emoji in the UI); success and failure
    # are separated by list (results vs errors) instead of a tick character.
    _use(monkeypatch, FakeClient(fail={"add_worklog": JiraError("no time tracking")}))
    out = _run(uid, set(), time_raw="15m")
    assert any(r.startswith("Comment") for r in out.results)
    assert out.errors and all(not e.startswith("Comment") for e in out.errors)


def test_settings_page_no_longer_references_a_missing_module():
    from pathlib import Path

    assert (
        "snipeit"
        not in (Path(__file__).resolve().parents[1] / "views" / "settings.py")
        .read_text(encoding="utf-8")
        .lower()
    )


def test_audit_trail_records_the_posted_comment(uid, monkeypatch):
    client = FakeClient()
    _use(monkeypatch, client)
    js.add_comment(uid, "AUD-1", "audited body", idempotency_key="aud")
    with SessionLocal() as db:
        row = db.scalar(
            select(AuditLog).where(
                AuditLog.entity_id == "AUD-1", AuditLog.action == "jira_comment"
            )
        )
    assert row is not None


# --------------------------------------------------------------------- independent action selection
@pytest.fixture
def isolated_jira_actions(monkeypatch):
    calls = []

    def add_comment(user_id, issue_key, body, **kwargs):
        calls.append(("comment", body))
        return True

    def log_work(user_id, issue_key, raw):
        calls.append(("worklog", raw))
        return raw

    def transition(user_id, issue_key, ids, labels=None):
        calls.append(("transition", tuple(ids), tuple(labels or [])))
        return True

    monkeypatch.setattr(js, "add_comment", add_comment)
    monkeypatch.setattr(js, "log_work", log_work)
    monkeypatch.setattr(js, "multi_step_transition", transition)
    return calls


def test_comment_only_action(isolated_jira_actions):
    out = flow.run_post_steps(
        7, "PROJ-1", comment="Hello", internal=False, idempotency_key="c1", done=set()
    )
    assert out.ok and isolated_jira_actions == [("comment", "Hello")]


def test_worklog_only_action(isolated_jira_actions):
    out = flow.run_post_steps(
        7,
        "PROJ-1",
        comment="",
        internal=False,
        idempotency_key="w1",
        done=set(),
        time_raw="15m",
    )
    assert out.ok and isolated_jira_actions == [("worklog", "15m")]


def test_transition_only_action(isolated_jira_actions):
    out = flow.run_post_steps(
        7,
        "PROJ-1",
        comment="",
        internal=False,
        idempotency_key="t1",
        done=set(),
        chain=[("11", "To Do")],
    )
    assert out.ok and isolated_jira_actions == [("transition", ("11",), ("To Do",))]


def test_worklog_and_transition_without_comment(isolated_jira_actions):
    out = flow.run_post_steps(
        7,
        "PROJ-1",
        comment="",
        internal=False,
        idempotency_key="wt1",
        done=set(),
        time_raw="30m",
        chain=[("11", "To Do")],
    )
    assert out.ok
    assert [c[0] for c in isolated_jira_actions] == ["worklog", "transition"]


def test_empty_comment_does_not_block_worklog(isolated_jira_actions):
    out = flow.run_post_steps(
        7,
        "PROJ-1",
        comment="  ",
        internal=False,
        idempotency_key="w2",
        done=set(),
        time_raw="1h",
    )
    assert out.ok and isolated_jira_actions == [("worklog", "1h")]


def test_empty_comment_does_not_block_transition(isolated_jira_actions):
    out = flow.run_post_steps(
        7,
        "PROJ-1",
        comment="",
        internal=False,
        idempotency_key="t2",
        done=set(),
        chain=[("11", "To Do")],
    )
    assert out.ok and isolated_jira_actions[0][0] == "transition"


def test_all_actions_empty_is_rejected(isolated_jira_actions):
    out = flow.run_post_steps(
        7, "PROJ-1", comment="", internal=False, idempotency_key="empty", done=set()
    )
    assert not out.ok and not out.results
    assert any("at least one" in error.lower() for error in out.errors)
    assert isolated_jira_actions == []


def test_comment_failure_does_not_block_worklog_and_retry_skips_worklog(monkeypatch):
    calls = []
    comment_attempts = {"count": 0}

    def add_comment(*args, **kwargs):
        calls.append("comment")
        comment_attempts["count"] += 1
        if comment_attempts["count"] == 1:
            raise JiraError("comment unavailable")
        return True

    def log_work(*args, **kwargs):
        calls.append("worklog")
        return "15m"

    monkeypatch.setattr(js, "add_comment", add_comment)
    monkeypatch.setattr(js, "log_work", log_work)
    done = set()
    first = flow.run_post_steps(
        7,
        "PROJ-1",
        comment="Hello",
        internal=False,
        idempotency_key="retry-c",
        done=done,
        time_raw="15m",
    )
    assert first.errors and "time" in done and "comment" not in done
    second = flow.run_post_steps(
        7,
        "PROJ-1",
        comment="Hello",
        internal=False,
        idempotency_key="retry-c",
        done=done,
        time_raw="15m",
    )
    assert not second.errors
    assert calls == ["comment", "worklog", "comment"]


def test_transition_failure_after_worklog_does_not_repeat_worklog(monkeypatch):
    calls = []
    fail_transition = {"yes": True}

    def log_work(*args, **kwargs):
        calls.append("worklog")
        return "15m"

    def transition(*args, **kwargs):
        calls.append("transition")
        if fail_transition["yes"]:
            fail_transition["yes"] = False
            raise JiraError("transition unavailable")
        return True

    monkeypatch.setattr(js, "log_work", log_work)
    monkeypatch.setattr(js, "multi_step_transition", transition)
    done = set()
    first = flow.run_post_steps(
        7,
        "PROJ-1",
        comment="",
        internal=False,
        idempotency_key="retry-t",
        done=done,
        time_raw="15m",
        chain=[("11", "To Do")],
    )
    assert first.errors and "time" in done and "transition:0:11" not in done
    second = flow.run_post_steps(
        7,
        "PROJ-1",
        comment="",
        internal=False,
        idempotency_key="retry-t",
        done=done,
        time_raw="15m",
        chain=[("11", "To Do")],
    )
    assert not second.errors
    assert calls == ["worklog", "transition", "transition"]


def test_execution_fingerprint_changes_when_action_payload_changes():
    from services.jira_dialog_safety import execution_fingerprint

    base = {
        "issue_key": "PROJ-1",
        "comment": "Hello",
        "include_comment": True,
        "internal": False,
        "watchers": [],
        "file_fingerprints": [],
        "time_raw": "15m",
        "chain": [],
    }
    first = execution_fingerprint(**base)
    changed = dict(base, time_raw="30m")
    assert execution_fingerprint(**changed) != first
    assert execution_fingerprint(**base) == first


# --------------------------------------------------------------------- saved transition chains
class WorkflowClient:
    """A tiny workflow: each status offers only its own transitions (later steps appear later)."""

    GRAPH = {
        "Open": {"1": ("Plan", "Planned")},
        "Planned": {"2": ("Start Working", "In Progress")},
        "In Progress": {"3": ("Resolve", "Done")},
        "Done": {},
    }

    def __init__(self, fail_on=None):
        self.status, self.applied, self.fail_on = "Open", [], fail_on

    def list_transitions(self, key):
        return [{"id": tid, "name": name} for tid, (name, _to) in self.GRAPH[self.status].items()]

    def do_transition(self, key, tid):
        name, to = self.GRAPH[self.status][tid]
        if name == self.fail_on:
            self.fail_on = None
            raise JiraError("blocked by a workflow validator")
        self.applied.append(name)
        self.status = to


def test_saved_chain_runs_steps_that_only_appear_after_earlier_steps(uid, monkeypatch):
    client = WorkflowClient()
    _use(monkeypatch, client)
    chain = flow_preset(["Plan", "Start working", "Resolve"])  # note the different case
    out = _run(uid, set(), comment="", chain=chain, jira_project_key="PROJ")
    assert not out.errors and out.ok
    assert client.applied == ["Plan", "Start Working", "Resolve"] and client.status == "Done"


def test_saved_chain_stops_at_a_missing_step_and_resumes_after_the_last_good_one(uid, monkeypatch):
    client = WorkflowClient(fail_on="Start Working")
    _use(monkeypatch, client)
    chain, done = flow_preset(["Plan", "Start Working", "Resolve"]), set()
    first = _run(uid, done, comment="", chain=chain, jira_project_key="PROJ")
    assert len(first.errors) == 1 and client.applied == ["Plan"]
    second = _run(uid, done, comment="", chain=chain, jira_project_key="PROJ")
    assert not second.errors
    assert client.applied == ["Plan", "Start Working", "Resolve"]  # Plan was not repeated


def test_saved_chain_reports_what_was_available_when_a_step_is_missing(uid, monkeypatch):
    client = WorkflowClient()
    _use(monkeypatch, client)
    out = _run(uid, set(), comment="", chain=flow_preset(["Resolve"]), jira_project_key="PROJ")
    assert client.applied == [] and "not available" in out.errors[0] and "Plan" in out.errors[0]


def flow_preset(steps):
    from services.jira_dialog_helpers import preset_chain

    return preset_chain(steps)


# --------------------------------------------------------------------- the dialog really offers saved chains
def _dialog_script():
    """AppTest script: renders the Jira dialog body (the st.dialog wrapper is bypassed)."""
    from types import SimpleNamespace

    import streamlit as st

    import views.jira_action_dialog as dlg

    user = SimpleNamespace(id=st.session_state["_uid"], role="user", username="flow_user", full_name="Flow")
    project = SimpleNamespace(id=1, name="Library", key="SIT")
    dlg.jira_action_dialog.__wrapped__(user, project, "Hello", "rid")


def _dialog_at(monkeypatch, uid, chains, transitions):
    from streamlit.testing.v1 import AppTest

    import views.jira_action_dialog as dlg
    from services import jira_transition_chains as jtc

    monkeypatch.setattr(dlg, "JIRA_ENABLED", True)
    monkeypatch.setattr(dlg, "JIRA_BASE_URL", "https://jira.example.com")
    monkeypatch.setattr(js, "credential_status", lambda user_id: {"connected": True, "display_name": "Flow"})
    monkeypatch.setattr(js, "get_jira_project_key", lambda pid: "SIT")
    monkeypatch.setattr(js, "suggest_library_for_issue", lambda *a, **k: [])
    monkeypatch.setattr(js, "list_transitions_friendly", lambda *a, **k: transitions)
    monkeypatch.setattr(dlg, "chains_for_project", lambda key: [c for c in chains if c["jira_project_key"] in ("*", key)])
    del jtc
    at = AppTest.from_function(_dialog_script, default_timeout=30)
    at.session_state["_uid"] = uid
    at.session_state[dlg._sk("rid", "issue")] = {
        "key": "SIT-7", "summary": "Printer down", "status": "Open", "assignee": "A", "reporter": "R",
        "reporter_username": "r", "project_key": "SIT", "issuetype": "Task", "raw": {},
    }
    return at.run()


CHAINS = [
    {"id": 1, "jira_project_key": "*", "name": "Quick On hold", "steps": ["Plan", "On hold"], "sort_order": 0},
    {"id": 2, "jira_project_key": "OPS", "name": "Ops only", "steps": ["Close"], "sort_order": 1},
]
LIVE = [{"id": "1", "name": "Plan", "label": "Plan"}, {"id": "9", "name": "Cancel", "label": "Canceled"}]


def test_dialog_offers_the_saved_chains_for_the_tickets_project(uid, monkeypatch):
    at = _dialog_at(monkeypatch, uid, CHAINS, LIVE)
    assert not at.exception, [e.value for e in at.exception]
    box = next(s for s in at.selectbox if s.label == "Transition chain")
    assert list(box.options) == ["None", "Quick On hold"]  # the OPS-only chain is not offered on SIT-7


def test_choosing_a_chain_previews_its_steps_and_locks_the_manual_picker(uid, monkeypatch):
    at = _dialog_at(monkeypatch, uid, CHAINS, LIVE)
    next(s for s in at.selectbox if s.label == "Transition chain").select("Quick On hold")
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("From Open: Plan \u2192 On hold" in c.value for c in at.caption)
    assert next(m for m in at.multiselect if m.label.startswith("Transitions")).disabled
    post = next(b for b in at.button if b.label == "Post to Jira")
    assert not post.disabled  # first step "Plan" is available now


def test_chains_are_still_offered_when_none_can_start_from_the_status(uid, monkeypatch):
    # The picker always shows the project's chains. When none can start from the ticket's status,
    # the dialog says so and the chain check still blocks posting when that chain is selected.
    chains = [{"id": 3, "jira_project_key": "*", "name": "Resolve it", "steps": ["Resolve"], "sort_order": 0}]
    at = _dialog_at(monkeypatch, uid, chains, LIVE)
    assert not at.exception, [e.value for e in at.exception]
    box = next((s for s in at.selectbox if s.label == "Transition chain"), None)
    assert box is not None and "Resolve it" in list(box.options)
    assert any("No saved chain starts from" in c.value for c in at.caption)
def test_dialog_without_saved_chains_keeps_the_manual_picker_only(uid, monkeypatch):
    at = _dialog_at(monkeypatch, uid, [], LIVE)
    assert not at.exception
    assert not [s for s in at.selectbox if s.label == "Transition chain"]
    assert not next(m for m in at.multiselect if m.label.startswith("Transitions")).disabled


# --------------------------------------------------------------------- chains written as STATUS names
class StatusWorkflowClient:
    """Transition names differ from the statuses they lead to, like a real Jira workflow."""

    GRAPH = {
        "New": {"11": ("Triage", "To Do")},
        "To Do": {"21": ("Start Working", "In Progress")},
        "In Progress": {"31": ("Wait for customer", "Waiting for customer"), "32": ("Resolve", "Done")},
        "Waiting for customer": {"41": ("Customer replied", "In Progress")},
        "Done": {},
    }

    def __init__(self, status="New"):
        self.status, self.applied = status, []

    def list_transitions(self, key):
        return [{"id": tid, "name": n, "to": {"name": to}} for tid, (n, to) in self.GRAPH[self.status].items()]

    def do_transition(self, key, tid):
        _name, to = self.GRAPH[self.status][tid]
        self.applied.append(to)
        self.status = to


def _run_status_chain(uid, monkeypatch, steps, start="New"):
    from services.jira_dialog_helpers import preset_chain

    client = StatusWorkflowClient(start)
    _use(monkeypatch, client)
    out = _run(uid, set(), comment="", chain=preset_chain(steps, start), jira_project_key="PROJ")
    return client, out


def test_chain_of_status_names_new_to_todo_to_in_progress(uid, monkeypatch):
    client, out = _run_status_chain(uid, monkeypatch, ["To Do", "In Progress"])
    assert not out.errors and client.applied == ["To Do", "In Progress"] and client.status == "In Progress"


def test_chain_of_status_names_all_the_way_to_waiting_for_customer(uid, monkeypatch):
    client, out = _run_status_chain(uid, monkeypatch, ["To Do", "In Progress", "Waiting for customer"])
    assert not out.errors and client.status == "Waiting for customer"
    assert client.applied == ["To Do", "In Progress", "Waiting for customer"]


def test_a_single_step_chain_changes_only_one_status(uid, monkeypatch):
    client, out = _run_status_chain(uid, monkeypatch, ["To Do"])
    assert not out.errors and client.applied == ["To Do"] and client.status == "To Do"


def test_steps_the_ticket_has_already_passed_are_skipped(uid, monkeypatch):
    # same 3-step chain, but the ticket is already In Progress: only the last step runs
    client, out = _run_status_chain(
        uid, monkeypatch, ["To Do", "In Progress", "Waiting for customer"], start="In Progress"
    )
    assert not out.errors and client.applied == ["Waiting for customer"]
    # and a ticket already in To Do skips just the first step
    client, out = _run_status_chain(uid, monkeypatch, ["To Do", "In Progress"], start="To Do")
    assert client.applied == ["In Progress"]


def test_a_chain_that_is_already_complete_does_nothing():
    from services.jira_dialog_helpers import preset_chain

    assert preset_chain(["To Do", "In Progress"], "in progress") == []  # already at the end
    assert preset_chain(["To Do"], "To Do") == []
    assert preset_chain(["To Do", "In Progress"], "New") == [("name:To Do", "To Do"), ("name:In Progress", "In Progress")]
