"""Similar *resolved* Jira tickets, for reusing a past closing paragraph.

Complements ``jira_service.find_similar_open_issues`` (open tickets, duplicate check).
Only the search terms are taken from the ticket summary; every JQL literal is escaped
and the project key is validated before the query is built.
"""

from __future__ import annotations

import re
from typing import Any

_PROJECT_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{1,39}")
_KEY_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]+-\d+")
_WORD_RE = re.compile(r"[A-Za-z0-9]{4,}")
MAX_TERMS = 4
MAX_RESULTS = 5
FIELDS = "summary,status,resolution,resolutiondate,updated"


def _jql_literal(value: str) -> str:
    """Escape a value for inside a JQL double-quoted string."""
    return value.replace("\\", "\\\\").replace('"', '\\"')


def search_terms(summary: str) -> list[str]:
    """Up to four alphanumeric words of length >= 4, in order, without duplicates."""
    seen: set[str] = set()
    out: list[str] = []
    for word in _WORD_RE.findall(summary or ""):
        low = word.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(word)
        if len(out) == MAX_TERMS:
            break
    return out


def build_resolved_jql(project_key: str, issue_key: str, summary: str) -> str | None:
    """Return a JQL query for similar resolved tickets, or None if the input is unsafe/empty."""
    project_key = (project_key or "").strip()
    issue_key = (issue_key or "").strip()
    if not _PROJECT_RE.fullmatch(project_key) or not _KEY_RE.fullmatch(issue_key):
        return None
    terms = search_terms(summary)
    if not terms:
        return None
    text = " ".join(_jql_literal(t) for t in terms)
    return (
        f'project = "{_jql_literal(project_key)}" '
        f'AND statusCategory = Done '
        f'AND key != "{_jql_literal(issue_key)}" '
        f'AND text ~ "{text}" '
        f"ORDER BY resolutiondate DESC"
    )


def to_match(issue: dict[str, Any]) -> dict[str, Any]:
    """Flatten a Jira search result into what the dialog shows."""
    fields = issue.get("fields") or {}
    status = (fields.get("status") or {}).get("name") or ""
    resolution = (fields.get("resolution") or {}).get("name") or ""
    return {
        "key": issue.get("key") or "",
        "summary": fields.get("summary") or "",
        "status": status,
        "resolution": resolution,
        "resolved_at": fields.get("resolutiondate") or "",
    }


def find_similar_resolved(user_id: int, issue: dict, *, limit: int = MAX_RESULTS) -> list[dict]:
    """Up to ``limit`` resolved tickets in the same Jira project, most recently resolved first."""
    from services.jira_service import get_client_for_user

    key = issue.get("key") or ""
    project_key = issue.get("project_key") or key.split("-", 1)[0]
    jql = build_resolved_jql(project_key, key, issue.get("summary") or "")
    if not jql:
        return []
    client = get_client_for_user(user_id)
    raw = client.search_issues(jql, max_results=max(1, int(limit)), fields=FIELDS)
    return [to_match(i) for i in raw or []]
