"""Searchable library of approved resolution notes, with full Create / Read / Edit / Delete.

Every mutating function enforces RBAC itself (never trusts the UI), checks project
access, and writes an audit record in the same transaction.

Permissions (see auth.PERMISSIONS):
  read    -> "view"          plus access to the note's project
  create  -> "save_library"  (manager and above)
  edit    -> "edit"          (manager and above, within assigned projects)
  delete  -> manager or admin (managers within assigned projects only)
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from auth import allowed
from database import Base, SessionLocal, engine, ensure_tables
from services.audit_service import record as audit

logger = logging.getLogger(__name__)

MAX_TITLE = 240
MAX_NOTES = 20000
MAX_URL = 1000
MAX_LIST = 100


class NotesError(ValueError):
    """Validation or authorisation failure that is safe to show to the user."""


class ResolutionNote(Base):
    __tablename__ = "resolution_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(240), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    confluence_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


def _ensure_table() -> None:
    try:
        ensure_tables(ResolutionNote)
    except Exception:
        logger.exception("Could not ensure resolution_notes table")


# --------------------------------------------------------------------------- #
# Validation and authorisation helpers
# --------------------------------------------------------------------------- #
def _require(role: str, permission: str) -> None:
    if not allowed(role, permission):
        raise NotesError("You do not have permission to do that.")


def _check_project(user_id: int, role: str, project_id: int | None) -> None:
    from services.project_access import visible_project_ids

    ids = visible_project_ids(user_id, role)
    if ids is None:
        return  # admin / superadmin
    if project_id is None or int(project_id) not in ids:
        raise NotesError("You do not have access to this project.")


def _clean(title: str, notes: str, confluence_url: str | None) -> tuple[str, str, str | None]:
    title = (title or "").strip() or "Resolution note"
    body = (notes or "").strip()
    url = (confluence_url or "").strip() or None
    if not body:
        raise NotesError("Resolution notes cannot be empty.")
    if len(title) > MAX_TITLE or len(body) > MAX_NOTES:
        raise NotesError("The title or notes are too long.")
    if url is not None:
        if not url.lower().startswith(("https://", "http://")) or len(url) > MAX_URL:
            raise NotesError("The Confluence link must be an http(s) URL.")
    return title[:MAX_TITLE], body, url


def _as_dict(row: ResolutionNote) -> dict[str, Any]:
    return {
        "id": row.id,
        "project_id": row.project_id,
        "title": row.title or f"Note #{row.id}",
        "notes": row.notes or "",
        "confluence_url": row.confluence_url or "",
        "created_by": row.created_by,
        "updated_at": row.updated_at,
    }


# --------------------------------------------------------------------------- #
# Read
# --------------------------------------------------------------------------- #
def list_notes(project_id: int | None, *, user_id: int, role: str) -> list[dict]:
    """Notes for one library project, newest first. Requires view + project access."""
    _require(role, "view")
    _check_project(user_id, role, project_id)
    _ensure_table()
    with SessionLocal() as db:
        stmt = (
            select(ResolutionNote)
            .where(ResolutionNote.project_id == int(project_id))
            .order_by(ResolutionNote.id.desc())
            .limit(MAX_LIST)
        )
        return [_as_dict(r) for r in db.scalars(stmt).all()]


def get_note(note_id: int, *, user_id: int, role: str) -> dict[str, Any]:
    _require(role, "view")
    _ensure_table()
    with SessionLocal() as db:
        row = db.get(ResolutionNote, int(note_id))
        if row is None:
            raise NotesError("That resolution note no longer exists.")
        _check_project(user_id, role, row.project_id)
        return _as_dict(row)


# --------------------------------------------------------------------------- #
# Create / Edit / Delete
# --------------------------------------------------------------------------- #
def create_note(
    *,
    project_id: int,
    title: str,
    notes: str,
    confluence_url: str | None = None,
    user_id: int,
    role: str,
) -> int:
    _require(role, "save_library")
    _check_project(user_id, role, project_id)
    title, body, url = _clean(title, notes, confluence_url)
    _ensure_table()
    with SessionLocal() as db:
        row = ResolutionNote(
            project_id=int(project_id),
            title=title,
            notes=body,
            confluence_url=url,
            created_by=user_id,
        )
        db.add(row)
        db.flush()
        audit(db, user_id, "create", "resolution_note", row.id, title)
        db.commit()
        logger.info("resolution note created id=%s project=%s", row.id, project_id)
        return int(row.id)


def update_note(
    note_id: int,
    *,
    title: str,
    notes: str,
    confluence_url: str | None = None,
    user_id: int,
    role: str,
) -> None:
    _require(role, "edit")
    title, body, url = _clean(title, notes, confluence_url)
    _ensure_table()
    with SessionLocal() as db:
        row = db.get(ResolutionNote, int(note_id))
        if row is None:
            raise NotesError("That resolution note no longer exists.")
        _check_project(user_id, role, row.project_id)
        row.title, row.notes, row.confluence_url = title, body, url
        row.updated_by = user_id
        row.updated_at = datetime.now(timezone.utc)
        audit(db, user_id, "update", "resolution_note", row.id, title)
        db.commit()


def can_delete_notes(role: str) -> bool:
    """Admins delete any note. Managers delete notes only in projects they are assigned to."""
    return role in ("admin", "superadmin", "manager")


def delete_note(note_id: int, *, user_id: int, role: str) -> None:
    if not can_delete_notes(role):
        raise NotesError("You do not have permission to do that.")
    _ensure_table()
    with SessionLocal() as db:
        row = db.get(ResolutionNote, int(note_id))
        if row is None:
            raise NotesError("That resolution note no longer exists.")
        # Project access is checked for everyone, including admins, so the rule is one place.
        _check_project(user_id, role, row.project_id)
        title = row.title
        audit(db, user_id, "delete", "resolution_note", row.id, title)
        db.delete(row)
        db.commit()


# --------------------------------------------------------------------------- #
# Library format (what gets pasted into a Jira comment)
# --------------------------------------------------------------------------- #
def format_note_for_library(note: dict[str, Any]) -> str:
    """Render a note in the library's standard layout.

    Layout (plain text, Jira-safe):
        Resolution notes: <title>
        Reference: <confluence link>        (only when a link is stored)

        <notes body>
    """
    title = (note.get("title") or "Resolution note").strip()
    lines = [f"Resolution notes: {title}"]
    url = (note.get("confluence_url") or "").strip()
    if url:
        lines.append(f"Reference: {url}")
    lines.append("")
    lines.append((note.get("notes") or "").strip())
    return "\n".join(lines).strip() + "\n"
