"""Company branding for a self-hosted install: display name and logo.

Only the superadmin can change it. The logo is checked by its file signature, not only by the
browser's content type, and is size-limited. SVG is not accepted because it can carry scripts.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass

import streamlit as st

from database import CompanySettings, SessionLocal
from services.audit_service import record as audit

DEFAULT_NAME = "Jira Support Library"
MAX_NAME = 80
MAX_LOGO_BYTES = 256 * 1024
_SIGNATURES = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/webp": (b"RIFF",),
}


class BrandingError(ValueError):
    """Validation or permission failure that is safe to show in the UI."""


@dataclass(frozen=True)
class Branding:
    name: str
    logo_uri: str | None  # data: URI, or None when no logo is set


def _sniff(mime: str, data: bytes) -> bool:
    signatures = _SIGNATURES.get(mime)
    if not signatures or not data:
        return False
    if not any(data.startswith(sig) for sig in signatures):
        return False
    if mime == "image/webp" and data[8:12] != b"WEBP":
        return False
    return True


@st.cache_data(ttl=300, show_spinner=False)
def get_branding() -> Branding:
    """Cached for five minutes and cleared on every save."""
    with SessionLocal() as db:
        row = db.get(CompanySettings, 1)
        if row is None:
            return Branding(name=DEFAULT_NAME, logo_uri=None)
        name = (row.name or "").strip() or DEFAULT_NAME
        uri = None
        if row.logo_data and row.logo_mime:
            uri = f"data:{row.logo_mime};base64," + base64.b64encode(row.logo_data).decode("ascii")
        return Branding(name=name, logo_uri=uri)


def save_branding(
    user_id: int,
    role: str,
    *,
    name: str,
    logo: bytes | None = None,
    logo_mime: str | None = None,
    remove_logo: bool = False,
) -> None:
    if role != "superadmin":
        raise BrandingError("Only the superadmin can change branding.")
    name = (name or "").strip()
    if not name:
        raise BrandingError("The company name cannot be empty.")
    if len(name) > MAX_NAME:
        raise BrandingError(f"Keep the name under {MAX_NAME} characters.")
    if logo is not None:
        if logo_mime not in _SIGNATURES:
            raise BrandingError("Upload a PNG, JPEG or WebP image.")
        if len(logo) > MAX_LOGO_BYTES:
            raise BrandingError("The logo is larger than 256 KB. Use a smaller image.")
        if not _sniff(logo_mime, logo):
            raise BrandingError("The file is not a valid image of that type.")
    with SessionLocal() as db:
        row = db.get(CompanySettings, 1)
        if row is None:
            row = CompanySettings(id=1)
            db.add(row)
        row.name = name
        if remove_logo:
            row.logo_data, row.logo_mime = None, None
        elif logo is not None:
            row.logo_data, row.logo_mime = logo, logo_mime
        audit(db, user_id, "branding_update", "company", "1", name)
        db.commit()
    get_branding.clear()
