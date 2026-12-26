"""User preference service.

Persists per-user appearance settings and turns them into a small block of CSS
*design tokens*. All component styling lives in ``assets/styles.css`` and reads
those tokens, so a theme change never needs per-widget ``!important`` rules.

The default palette follows the Microsoft Fluent / Windows 11 / Microsoft 365
application theme (light and dark) so text labels, icons and contrast remain
readable and consistent. Users can still override accent colour, density,
fonts, etc.

Public API:
    get_preferences(user_id)             -> dict
    save_preferences(user_id, values)    -> dict
    reset_preferences(user_id)           -> dict
    preference_css(prefs, *, sidebar_collapsed=False) -> str   (a <style> block)
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from typing import Any

from sqlalchemy import select

from database import SessionLocal, UserPreference

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #
DEFAULTS: dict[str, Any] = {
    "theme": "light",  # Microsoft-style default
    "accent_color": "#0F6CBD",  # Fluent 2 web brand[80]
    "font_family": "DM Sans",  # body; Segoe UI is also allowed
    "font_scale": 100,
    "code_font_size": 12,
    "line_height": 160,
    "density": "comfortable",
    "card_columns": 3,
    "border_radius": 8,
    "reduce_motion": False,
    "high_contrast": False,
    "compact_sidebar": False,
}

# Body font only. Headings (Syne) and code (IBM Plex Mono) always stay on-brand.
ALLOWED_FONTS: tuple[str, ...] = (
    "DM Sans",
    "Segoe UI",
    "Arial",
    "Verdana",
    "Tahoma",
    "Georgia",
)
ALLOWED_THEMES: tuple[str, ...] = ("light", "dark", "system")
ALLOWED_DENSITIES: tuple[str, ...] = ("compact", "comfortable", "spacious")

SIDEBAR_WIDTH = "252px"  # prototype --sb-w
SIDEBAR_WIDTH_COMPACT = "220px"
SIDEBAR_WIDTH_COLLAPSED = "64px"

_DENSITY_PADDING = {"compact": ".32rem", "comfortable": ".45rem", "spacious": ".65rem"}
_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")

# Official Fluent 2 Design System alias tokens
# Source: https://fluent2.microsoft.design/color-tokens
# Brand ramp: Fluent web brand (brand[80] = #0F6CBD) with Communication Blue fallback accent.
# App CSS variables are mapped to the closest official alias tokens so light/dark/high-contrast
# and future brand swaps stay consistent.

LIGHT_TOKENS: dict[str, str] = {
    # Surfaces  (colorNeutralBackground*)
    "bg": "#FFFFFF",          # colorNeutralBackground1
    "bg2": "#FFFFFF",         # colorNeutralBackground1 (cards / elevated)
    "bg3": "#F5F5F5",         # colorNeutralBackground3 ≈ grey[96]
    "sb": "#F3F3F3",          # sidebar / panel (neutral, Fluent style)
    "sb2": "#EBEBEB",
    # Borders   (colorNeutralStroke*)
    "border": "#E0E0E0",      # colorNeutralStroke2 / subtle
    "border2": "#C7C7C7",     # colorNeutralStroke1-ish
    # Text      (colorNeutralForeground*)
    "text": "#242424",        # colorNeutralForeground1 (grey[14])
    "text2": "#616161",       # colorNeutralForeground2 (grey[26])
    "text3": "#8A8886",       # colorNeutralForeground3 (grey[38])
    # Brand / accent
    "accent-hover": "#115EA3",  # brand[70]
    "on-accent": "#FFFFFF",     # colorNeutralForegroundOnBrand
    "on-hero": "#FFFFFF",
    "hover-bg": "rgba(0, 0, 0, 0.04)",
    "active-bg": "#EBF3FC",     # brand tint
    "active-fg": "#0F6CBD",     # brand[80]
    # Sidebar semantics (neutral + brand active)
    "on-sidebar": "#616161",
    "on-sidebar-strong": "#242424",
    "on-sidebar-weak": "#8A8886",
    "sb-border": "#E0E0E0",
    "sb-hover-bg": "rgba(0, 0, 0, 0.04)",
    "sb-active-bg": "#EBF3FC",
    "sb-active-bar": "#0F6CBD",  # colorBrandStroke1 / brand[80]
    "link": "#0F6CBD",           # colorBrandForegroundLink ≈ brand[70-80]
    # Status (Fluent shared / status)
    "green": "#0B6A0B",          # success
    "green-text": "#0B6A0B",
    "red": "#C50F1F",            # danger (cranberry family)
    "red-text": "#A4262C",
    "amber": "#835C00",          # warning
    "amber-text": "#835C00",
    # Elevation
    "sh": "0 1px 2px rgba(0, 0, 0, 0.06), 0 1px 3px rgba(0, 0, 0, 0.04)",
    "sh2": "0 4px 12px rgba(0, 0, 0, 0.10), 0 2px 4px rgba(0, 0, 0, 0.06)",
    "foot": "#F5F5F5",
    "chip-bg": "rgba(15, 108, 189, 0.08)",
    "chip-border": "rgba(15, 108, 189, 0.18)",
    "chip-fg": "var(--accent)",
    "scheme": "light",
}

DARK_TOKENS: dict[str, str] = {
    # Surfaces
    "bg": "#1F1F1F",          # colorNeutralBackground1 (dark)
    "bg2": "#2C2C2C",         # elevated / cards
    "bg3": "#333333",
    "sb": "#252525",
    "sb2": "#1F1F1F",
    # Borders
    "border": "#3B3B3B",
    "border2": "#5C5C5C",
    # Text
    "text": "#FFFFFF",        # colorNeutralForeground1
    "text2": "#D1D1D1",       # colorNeutralForeground2
    "text3": "#A19F9D",       # colorNeutralForeground3
    # Brand
    "accent-hover": "#479EF5",  # brand[100]
    "on-accent": "#FFFFFF",
    "on-hero": "#FFFFFF",
    "hover-bg": "rgba(255, 255, 255, 0.06)",
    "active-bg": "#004578",
    "active-fg": "#C2E7FF",
    # Sidebar
    "on-sidebar": "#D1D1D1",
    "on-sidebar-strong": "#FFFFFF",
    "on-sidebar-weak": "#A19F9D",
    "sb-border": "#3B3B3B",
    "sb-hover-bg": "rgba(255, 255, 255, 0.06)",
    "sb-active-bg": "#004578",
    "sb-active-bar": "#479EF5",  # brand[100]
    "link": "#479EF5",
    # Status
    "green": "#6CCB5F",
    "green-text": "#6CCB5F",
    "red": "#F1707B",
    "red-text": "#F1707B",
    "amber": "#FCE100",
    "amber-text": "#FCE100",
    # Elevation
    "sh": "0 2px 8px rgba(0, 0, 0, 0.40)",
    "sh2": "0 8px 24px rgba(0, 0, 0, 0.55)",
    "foot": "#333333",
    "chip-bg": "rgba(71, 158, 245, 0.12)",
    "chip-border": "rgba(71, 158, 245, 0.28)",
    "chip-fg": "#479EF5",
    "scheme": "dark",
}

# High-contrast mode strengthens secondary text and borders for WCAG AA+.
_HC_LIGHT = {
    "text2": "#3B3A39",
    "text3": "#505050",
    "border": "#8A8886",
    "border2": "#605E5C",
    "on-sidebar": "#3B3A39",
    "on-sidebar-weak": "#505050",
    "sb-border": "#8A8886",
}
_HC_DARK = {
    "text2": "#F3F2F1",
    "text3": "#C8C6C4",
    "border": "#605E5C",
    "border2": "#8A8886",
    "on-sidebar": "#F3F2F1",
    "on-sidebar-weak": "#C8C6C4",
    "sb-border": "#8A8886",
}


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
def _as_int(value: Any, fallback: int, *, low: int, high: int) -> int:
    try:
        return min(max(int(value), low), high)
    except (TypeError, ValueError):
        return fallback


def _as_bool(value: Any, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return fallback



def _relative_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    channels = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = channels
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _accent_is_readable(hex_color: str) -> bool:
    """The accent is a button fill with white labels, so require WCAG AA 4.5:1."""
    return 1.05 / (_relative_luminance(hex_color) + 0.05) >= 4.5


def _validated(values: Mapping[str, Any]) -> dict[str, Any]:
    """Return a fully-populated, validated preferences dict."""
    raw = {**DEFAULTS, **{k: v for k, v in values.items() if k in DEFAULTS}}

    theme = str(raw["theme"]).strip().lower()
    font = str(raw["font_family"]).strip()
    accent = str(raw["accent_color"]).strip()
    density = str(raw["density"]).strip().lower()

    return {
        "theme": theme if theme in ALLOWED_THEMES else DEFAULTS["theme"],
        "accent_color": accent
        if _HEX_COLOR_RE.match(accent) and _accent_is_readable(accent)
        else DEFAULTS["accent_color"],
        "font_family": font if font in ALLOWED_FONTS else DEFAULTS["font_family"],
        "font_scale": _as_int(
            raw["font_scale"], DEFAULTS["font_scale"], low=85, high=130
        ),
        "code_font_size": _as_int(
            raw["code_font_size"], DEFAULTS["code_font_size"], low=10, high=18
        ),
        "line_height": _as_int(
            raw["line_height"], DEFAULTS["line_height"], low=120, high=200
        ),
        "density": density if density in ALLOWED_DENSITIES else DEFAULTS["density"],
        "card_columns": _as_int(
            raw["card_columns"], DEFAULTS["card_columns"], low=2, high=4
        ),
        "border_radius": _as_int(
            raw["border_radius"], DEFAULTS["border_radius"], low=0, high=24
        ),
        "reduce_motion": _as_bool(raw["reduce_motion"], DEFAULTS["reduce_motion"]),
        "high_contrast": _as_bool(raw["high_contrast"], DEFAULTS["high_contrast"]),
        "compact_sidebar": _as_bool(
            raw["compact_sidebar"], DEFAULTS["compact_sidebar"]
        ),
    }


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #
def get_preferences(user_id: int) -> dict[str, Any]:
    """Return validated preferences (defaults when the user has no row yet)."""
    try:
        with SessionLocal() as db:
            row = db.scalar(
                select(UserPreference).where(UserPreference.user_id == user_id)
            )
            if row is None:
                return dict(DEFAULTS)
            return _validated(
                {key: getattr(row, key, DEFAULTS[key]) for key in DEFAULTS}
            )
    except Exception:
        logger.exception("get_preferences failed for user %s", user_id)
        return dict(DEFAULTS)


def save_preferences(user_id: int, values: Mapping[str, Any]) -> dict[str, Any]:
    clean = _validated(values)
    try:
        with SessionLocal() as db:
            row = db.scalar(
                select(UserPreference).where(UserPreference.user_id == user_id)
            )
            if row is None:
                row = UserPreference(user_id=user_id)
                db.add(row)
            for key, value in clean.items():
                setattr(row, key, value)
            db.commit()
    except Exception:
        logger.exception("save_preferences failed for user %s", user_id)
        raise
    return clean


def reset_preferences(user_id: int) -> dict[str, Any]:
    try:
        with SessionLocal() as db:
            row = db.scalar(
                select(UserPreference).where(UserPreference.user_id == user_id)
            )
            if row is not None:
                db.delete(row)
                db.commit()
    except Exception:
        logger.exception("reset_preferences failed for user %s", user_id)
        raise
    return dict(DEFAULTS)


# --------------------------------------------------------------------------- #
# CSS tokens
# --------------------------------------------------------------------------- #
def _token_block(tokens: Mapping[str, str], *, high_contrast: bool) -> str:
    merged = dict(tokens)
    if high_contrast:
        merged.update(_HC_DARK if tokens["scheme"] == "dark" else _HC_LIGHT)
    lines = [f"--{name}:{value};" for name, value in merged.items() if name != "scheme"]
    lines.append(f"color-scheme:{merged['scheme']};")
    return "".join(lines)


def preference_css(
    preferences: Mapping[str, Any] | None,
    *,
    sidebar_collapsed: bool = False,
) -> str:
    """Return a ``<style>`` block that sets every design token for the user.

    ``theme == "system"`` follows the OS via ``prefers-color-scheme`` in pure
    CSS, so no server-side (and unreliable) colour-scheme detection is needed.
    """
    prefs = _validated(preferences or {})
    hc = prefs["high_contrast"]
    radius = prefs["border_radius"]

    if sidebar_collapsed:
        sidebar_width = SIDEBAR_WIDTH_COLLAPSED
    elif prefs["compact_sidebar"]:
        sidebar_width = SIDEBAR_WIDTH_COMPACT
    else:
        sidebar_width = SIDEBAR_WIDTH

    shared = (
        f"--accent:{prefs['accent_color']};"
        f"--sans:'{prefs['font_family']}','DM Sans','DM Sans Fallback','Segoe UI',system-ui,sans-serif;"
        f"--rc:{radius}px;--r:{radius + 2}px;--r2:{radius * 2}px;"
        f"--density-pad:{_DENSITY_PADDING[prefs['density']]};"
        f"--code-size:{prefs['code_font_size']}px;"
        f"--code-lh:{prefs['line_height'] / 100:.2f};"
        f"--sb-w:{sidebar_width};"
        f"--sb-rail-w:{SIDEBAR_WIDTH_COLLAPSED};"
    )

    light = _token_block(LIGHT_TOKENS, high_contrast=hc)
    dark = _token_block(DARK_TOKENS, high_contrast=hc)

    if prefs["theme"] == "dark":
        palette = f":root{{{dark}}}"
    elif prefs["theme"] == "system":
        palette = (
            f":root{{{light}}}@media (prefers-color-scheme: dark){{:root{{{dark}}}}}"
        )
    else:
        palette = f":root{{{light}}}"

    extras = f"html{{font-size:{prefs['font_scale']}%;}}"
    if prefs["reduce_motion"]:
        extras += (
            ":root *,:root *::before,:root *::after{animation:none!important;"
            "transition-property:color,background-color,border-color,box-shadow,opacity,filter!important;"
            "scroll-behavior:auto!important;}"
        )

    return f'<style id="jsl-user-tokens">:root{{{shared}}}{palette}{extras}</style>'
