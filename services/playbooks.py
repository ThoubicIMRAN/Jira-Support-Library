"""Playbooks: ordered steps for common requests, with progress shown in the Jira dialog.

A playbook is data (name and ordered steps). Progress is read from the dialog's current
state. A step is marked done only when the app can see it, for example a comment body or a
time value. Steps the app cannot see (filled fields, posting) stay marked as manual.
"""

from __future__ import annotations

from dataclasses import dataclass

LOAD, FILL, TIME, TRANSITION, POST = "load", "fill", "time", "transition", "post"


@dataclass(frozen=True)
class Step:
    key: str
    label: str
    checkable: bool  # True when the dialog state can show it as done


@dataclass(frozen=True)
class Playbook:
    name: str
    summary: str
    steps: tuple[Step, ...]


_STANDARD = (
    Step(LOAD, "Load the template", True),
    Step(FILL, "Fill the bracket fields", False),
    Step(TIME, "Log time spent", True),
    Step(TRANSITION, "Move the ticket", True),
    Step(POST, "Post the comment", False),
)

PLAYBOOKS: tuple[Playbook, ...] = (
    Playbook("Password reset", "Verify identity, reset, confirm with the user.", _STANDARD),
    Playbook("Access request", "Check approval, grant access, record the change.", _STANDARD),
    Playbook("Sev1 major", "Major incident: update, time, escalate, post.", _STANDARD),
)


def by_name(name: str) -> Playbook | None:
    return next((p for p in PLAYBOOKS if p.name == name), None)


def progress(playbook: Playbook, *, body: str, time_raw: str, transition_chosen: bool) -> list[dict]:
    """One entry per step: {label, status} where status is done | todo | manual."""
    seen = {
        LOAD: bool((body or "").strip()),
        TIME: bool((time_raw or "").strip()),
        TRANSITION: transition_chosen,
    }
    out: list[dict] = []
    for step in playbook.steps:
        if not step.checkable:
            status = "manual"
        else:
            status = "done" if seen.get(step.key) else "todo"
        out.append({"label": step.label, "status": status})
    return out


def summary_counts(rows: list[dict]) -> tuple[int, int]:
    """(done, total) counting only the steps the app can check."""
    checkable = [r for r in rows if r["status"] != "manual"]
    return sum(1 for r in checkable if r["status"] == "done"), len(checkable)
