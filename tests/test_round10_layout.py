"""Round 10: the approved layout. Icon rail, context panel, panel-driven views, role filtering."""

from __future__ import annotations

import re
from pathlib import Path

from utils import panel_state as ps

ROOT = Path(__file__).resolve().parents[1]


def test_views_are_chosen_in_the_panel_not_in_tabs():
    for rel in ("views/my_dashboard.py", "views/support.py", "views/ai_assistant.py", "views/settings.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert "ps.current(" in src, rel
    dashboard = (ROOT / "views" / "my_dashboard.py").read_text(encoding="utf-8")
    assert "overview, queue_tab, unassigned_tab" not in dashboard


def test_panel_state_defaults_and_selection(monkeypatch):
    store = {}

    class FakeState(dict):
        pass

    import streamlit as st

    monkeypatch.setattr(st, "session_state", FakeState(), raising=False)
    assert ps.current("dashboard", ("Overview", "My queue"), "Overview") == "Overview"
    ps.select("dashboard", "My queue")
    assert ps.current("dashboard", ("Overview", "My queue"), "Overview") == "My queue"
    assert ps.current("dashboard", ("Overview",), "Overview") == "Overview"  # unknown value falls back


def test_rail_is_filtered_by_role_for_admin_items():
    src = (ROOT / "components" / "rail.py").read_text(encoding="utf-8")
    assert 'allowed(user.role, "manage_content")' in src
    assert 'allowed(user.role, "view_health")' in src


def test_rail_has_no_duplicate_admin_health_entry_in_admin_sections():
    src = (ROOT / "views" / "admin_settings.py").read_text(encoding="utf-8")
    assert '("Health", "view_health"' not in src


def test_desktop_has_no_collapse_control_and_mobile_has_the_drawer():
    css = (ROOT / "assets" / "bookbase.css").read_text(encoding="utf-8")
    desktop, mobile = css.split("@media (max-width: 768px)", 1)
    assert "stSidebarCollapseButton" in desktop and "display: none !important" in desktop
    assert "stExpandSidebarButton" in mobile and "jsl_mobile_nav" in css


def test_stylesheet_has_no_less_than_character():
    css = (ROOT / "assets" / "bookbase.css").read_text(encoding="utf-8")
    assert "<" not in css  # the sanitiser would drop the whole stylesheet


def test_no_emoji_introduced_in_layout_code():
    emoji = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
    for rel in ("components/rail.py", "views/side_panel.py", "utils/panel_state.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert not emoji.search(src), rel
