"""Round 14: native dropdowns, menus, date fields and dialog controls follow the app theme."""

from __future__ import annotations

import re
from pathlib import Path

from services.preference_service import preference_css

ROOT = Path(__file__).resolve().parents[1]


def _css() -> str:
    return (ROOT / "assets" / "bookbase.css").read_text(encoding="utf-8")


def test_dark_palette_declares_dark_color_scheme_and_light_declares_light():
    dark = preference_css({"theme": "dark"})
    light = preference_css({"theme": "light"})
    assert "color-scheme:dark" in dark and "color-scheme:light" not in dark
    assert "color-scheme:light" in light and "color-scheme:dark" not in light


def test_system_palette_switches_color_scheme_with_the_os_preference():
    system = preference_css({"theme": "system"})
    assert "color-scheme:light" in system and "prefers-color-scheme: dark" in system
    assert "color-scheme:dark" in system


def test_overlay_rules_use_tokens_not_hard_coded_theme_colors():
    block = _css().split("Native overlays and fields follow the app theme.", 1)[1]
    assert "var(--bg2)" in block and "var(--text)" in block
    # no literal light/dark palette values inside the overlay block
    assert not re.search(r"#(?:fff|ffffff|111827|0b0f1c|e8edf8|eef2fb)\b", block, re.IGNORECASE)


def test_overlay_rules_cover_menus_options_date_fields_and_dialog_close():
    block = _css().split("Native overlays and fields follow the app theme.", 1)[1]
    for selector in (
        '[role="listbox"]',
        '[role="option"]',
        '[data-testid="stDateInputField"]',
        '[role="dialog"]',
        'button[aria-label="Close"]',
        '[role="option"][aria-selected="true"]',
    ):
        assert selector in block, selector


def test_stylesheet_has_no_less_than_character():
    assert "<" not in _css()
