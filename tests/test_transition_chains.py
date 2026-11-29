"""Package 3 transition chain CRUD (app DB)."""

from __future__ import annotations

from sqlalchemy import select

from database import SessionLocal, init_db
from services import jira_transition_chains as chains
from services.jira_transition_chains import JiraTransitionChain


def test_transition_chain_crud_roundtrip():
    init_db()
    with SessionLocal() as db:
        for row in db.scalars(
            select(JiraTransitionChain).where(
                JiraTransitionChain.name == "ci-test-chain"
            )
        ).all():
            db.delete(row)
        db.commit()

    chains.upsert_transition_chain(
        jira_project_key="*",
        name="ci-test-chain",
        steps=["Start Progress", "Resolve Issue"],
        sort_order=0,
    )
    listed = chains.list_transition_chains()
    match = [c for c in listed if c["name"] == "ci-test-chain"]
    assert match, "chain should be listed"
    assert match[0]["steps"] == ["Start Progress", "Resolve Issue"]
    chains.delete_transition_chain(match[0]["id"])
    listed2 = chains.list_transition_chains()
    assert not any(c["name"] == "ci-test-chain" for c in listed2)


def test_resolve_chain_to_labels_matches_raw_and_friendly(monkeypatch):
    def fake_list(user_id, issue_key, jira_project_key=None):
        return [
            {"id": "1", "name": "Start Progress", "label": "Start"},
            {"id": "2", "name": "Resolve Issue", "label": "Resolve"},
        ]

    monkeypatch.setattr("services.jira_service.list_transitions_friendly", fake_list)
    labels = chains.resolve_chain_to_labels(
        1, "SIT-1", ["Start Progress", "Resolve Issue"], jira_project_key="SIT"
    )
    assert labels == ["Start", "Resolve"]


def _reset_chains():
    with SessionLocal() as db:
        for row in db.scalars(select(JiraTransitionChain)).all():
            db.delete(row)
        db.commit()


def test_chains_for_project_prefers_the_project_chain_and_hides_other_projects():
    _reset_chains()
    chains.upsert_transition_chain(jira_project_key="*", name="Quick On hold", steps=["Plan", "Hold"], sort_order=2)
    chains.upsert_transition_chain(jira_project_key="SIT", name="Quick On hold", steps=["Plan", "Pause"], sort_order=2)
    chains.upsert_transition_chain(jira_project_key="OPS", name="Ops only", steps=["Close"], sort_order=1)
    chains.upsert_transition_chain(jira_project_key="*", name="Cancel", steps=["Canceled"], sort_order=1)

    sit = {c["name"]: c for c in chains.chains_for_project("SIT")}
    assert set(sit) == {"Quick On hold", "Cancel"}  # OPS-only chain is not offered on SIT tickets
    assert sit["Quick On hold"]["steps"] == ["Plan", "Pause"]  # project chain beats the * chain
    assert [c["name"] for c in chains.chains_for_project("SIT")] == ["Cancel", "Quick On hold"]  # sort_order, then name
    assert {c["name"] for c in chains.chains_for_project(None)} == {"Quick On hold", "Cancel"}  # only * chains
    _reset_chains()


def test_first_step_problem_only_blocks_when_the_first_step_is_unavailable():
    from services.jira_dialog_helpers import first_step_problem, preset_chain

    live = [{"id": "1", "name": "Plan", "label": "Plan it"}, {"id": "9", "name": "Cancel", "label": "Canceled"}]
    assert first_step_problem(["plan", "Start Working"], live) == ""  # raw name, any case
    assert first_step_problem(["Plan it"], live) == ""  # friendly label
    assert "Start Working" in first_step_problem(["Start Working", "Plan"], live)
    assert first_step_problem(["Anything"], []) == ""  # Jira unreadable: never block
    assert preset_chain([" Plan ", "", "Resolve"]) == [("name:Plan", "Plan"), ("name:Resolve", "Resolve")]


def test_saving_the_same_chain_again_updates_it_and_keys_are_upper_cased():
    _reset_chains()
    chains.upsert_transition_chain(jira_project_key="sit", name="Hold", steps=["Plan"])
    chains.upsert_transition_chain(jira_project_key="SIT", name="Hold", steps=["Plan", "Pause"])  # no IntegrityError
    saved = [c for c in chains.list_transition_chains() if c["name"] == "Hold"]
    assert len(saved) == 1 and saved[0]["jira_project_key"] == "SIT" and saved[0]["steps"] == ["Plan", "Pause"]
    assert [c["name"] for c in chains.chains_for_project("sit")] == ["Hold"]  # lookups ignore case too
    _reset_chains()
