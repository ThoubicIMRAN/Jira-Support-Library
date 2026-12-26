"""Round 12: branding (superadmin only, validated logo), editable chains, category tree, What's New split."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from database import init_db
from services import branding_service as bs

ROOT = Path(__file__).resolve().parents[1]
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff" + b"\x00" * 64


@pytest.fixture(autouse=True)
def _db():
    init_db()


def test_only_the_superadmin_can_change_branding():
    with pytest.raises(bs.BrandingError):
        bs.save_branding(1, "admin", name="Acme")
    with pytest.raises(bs.BrandingError):
        bs.save_branding(1, "manager", name="Acme")


def test_branding_name_is_required_and_limited():
    with pytest.raises(bs.BrandingError):
        bs.save_branding(1, "superadmin", name="   ")
    with pytest.raises(bs.BrandingError):
        bs.save_branding(1, "superadmin", name="x" * (bs.MAX_NAME + 1))


def test_logo_must_match_its_declared_type_and_size():
    with pytest.raises(bs.BrandingError):
        bs.save_branding(1, "superadmin", name="Acme", logo=b"<svg onload=alert(1)>", logo_mime="image/png")
    with pytest.raises(bs.BrandingError):
        bs.save_branding(1, "superadmin", name="Acme", logo=PNG, logo_mime="image/jpeg")  # wrong signature
    with pytest.raises(bs.BrandingError):
        bs.save_branding(1, "superadmin", name="Acme", logo=PNG + b"x" * bs.MAX_LOGO_BYTES, logo_mime="image/png")
    with pytest.raises(bs.BrandingError):
        bs.save_branding(1, "superadmin", name="Acme", logo=b"x", logo_mime="image/svg+xml")


def test_valid_logo_is_stored_and_served_as_a_data_uri():
    from sqlalchemy import select

    from database import SessionLocal, User

    with SessionLocal() as db:
        uid = db.scalar(select(User.id).where(User.username == "admin")) or 1
    bs.save_branding(uid, "superadmin", name="Acme IT", logo=JPG, logo_mime="image/jpeg")
    got = bs.get_branding.__wrapped__()
    assert got.name == "Acme IT"
    assert got.logo_uri and got.logo_uri.startswith("data:image/jpeg;base64,")
    bs.save_branding(uid, "superadmin", name="Acme IT", remove_logo=True)
    assert bs.get_branding.__wrapped__().logo_uri is None


def test_branding_section_is_hidden_from_admins_by_permission():
    from auth import allowed

    assert allowed("superadmin", "manage_branding")
    assert not allowed("admin", "manage_branding")
    src = (ROOT / "views" / "admin_settings.py").read_text(encoding="utf-8")
    assert '("Branding", "manage_branding", _branding)' in src


def test_chain_edit_keeps_the_chain_id_and_refuses_a_clash():
    from services import jira_transition_chains as jtc

    jtc.upsert_transition_chain(jira_project_key="TST", name="Edit me", steps=["Plan"], sort_order=0)
    row = next(c for c in jtc.list_transition_chains("TST") if c["name"] == "Edit me")
    jtc.upsert_transition_chain(
        jira_project_key="TST", name="Edited", steps=["Plan", "Start Working"], sort_order=1, chain_id=row["id"]
    )
    after = next(c for c in jtc.list_transition_chains("TST") if c["id"] == row["id"])
    assert after["name"] == "Edited" and after["steps"] == ["Plan", "Start Working"]
    src = (ROOT / "views" / "jira_admin.py").read_text(encoding="utf-8")
    assert "Another chain already uses that name" in src and "chain_id=cid" in src


def test_sidebar_shows_categories_as_a_tree():
    src = (ROOT / "views" / "side_panel.py").read_text(encoding="utf-8")
    assert "children.setdefault(cat.parent_id" in src and "catchild_" in src
    assert "1 response\" if n == 1" in src or '"1 response"' in src


def test_whats_new_shows_the_latest_release_first_and_earlier_ones_collapsed():
    releases = json.loads((ROOT / "docs" / "releases.json").read_text(encoding="utf-8"))
    assert releases[0]["version"] == "2.7.0"
    assert any("Branding" in f for f in releases[0]["features"])
    src = (ROOT / "views" / "whats_new.py").read_text(encoding="utf-8")
    assert "Latest release" in src and "Earlier releases" in src
