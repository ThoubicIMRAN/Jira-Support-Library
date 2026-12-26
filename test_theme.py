"""Theme must follow Microsoft Fluent 2 Design System alias tokens."""

import re
from pathlib import Path

from services.preference_service import (
    ALLOWED_FONTS,
    DARK_TOKENS,
    DEFAULTS,
    LIGHT_TOKENS,
    preference_css,
)

ROOT = Path(__file__).resolve().parents[1]
# Quote style is the formatter's business (Prettier uses double quotes), so compare with quotes normalised.
CSS = (ROOT / "assets" / "styles.css").read_text(encoding="utf-8").replace('"', "'")

# Official Fluent 2 mapping used by preference_service
# https://fluent2.microsoft.design/color-tokens
FLUENT_LIGHT = {
    "bg": "#FFFFFF",          # colorNeutralBackground1
    "bg2": "#FFFFFF",
    "bg3": "#F5F5F5",         # colorNeutralBackground3
    "sb": "#F3F3F3",
    "border": "#E0E0E0",
    "text": "#242424",        # colorNeutralForeground1
    "text2": "#616161",       # colorNeutralForeground2
    "text3": "#8A8886",       # colorNeutralForeground3
}
FLUENT_DARK = {
    "bg": "#1F1F1F",
    "bg2": "#2C2C2C",
    "bg3": "#333333",
    "sb": "#252525",
    "border": "#3B3B3B",
    "text": "#FFFFFF",
    "text2": "#D1D1D1",
}


def test_light_tokens_match_fluent():
    for name, value in FLUENT_LIGHT.items():
        assert LIGHT_TOKENS[name] == value, f"{name}: {LIGHT_TOKENS[name]} != {value}"


def test_dark_tokens_match_fluent():
    for name, value in FLUENT_DARK.items():
        assert DARK_TOKENS[name] == value, f"{name}: {DARK_TOKENS[name]} != {value}"


def test_fluent_is_default_theme():
    assert DEFAULTS["theme"] == "light"
    assert DEFAULTS["accent_color"].upper() == "#0F6CBD"
    assert DEFAULTS["font_family"] == "DM Sans"


def test_stylesheet_has_no_angle_brackets():
    # st.html runs DOMPurify: a stray "<x>" in a comment makes it drop the whole sheet.
    assert "<" not in CSS


def test_card_accent_and_pinned_styles_are_present():
    assert "[class*='st-key-pcard_']::before" in CSS
    assert "height: 3px" in CSS
    assert ".jsl-proj-pinned" in CSS
    assert "border-left: 3px solid var(--pc)" in CSS


def test_response_card_index_is_zero_padded():
    from components.cards import format_card_index

    assert format_card_index(1) == "01"
    assert format_card_index(12) == "12"


def test_fonts_are_self_hosted_and_present():
    assert "googleapis" not in CSS
    for font in re.findall(r"url\('app/static/fonts/([^']+)'\)", CSS):
        assert (ROOT / "static" / "fonts" / font).exists(), font
    for family in ("Syne", "DM Sans", "IBM Plex Mono"):
        assert f"font-family: '{family}'" in CSS


def test_preference_css_emits_tokens():
    css = preference_css(DEFAULTS)
    assert "--bg:" in css or "--bg:" in css.replace(" ", "")
    assert "jsl-user-tokens" in css
