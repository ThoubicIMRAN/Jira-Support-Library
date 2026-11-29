"""Browser-side WebAuthn ceremonies exposed as a Streamlit component."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

from services.preference_service import DARK_TOKENS, DEFAULTS, LIGHT_TOKENS

_MODES = {"registration", "authentication", "signal_unknown"}


def _theme() -> dict[str, Any]:
    """Colours the component needs, so its frame follows light/dark/system and the accent colour."""
    prefs = st.session_state.get("user_preferences") or DEFAULTS
    pick = ("text", "text2", "border")
    return {
        "mode": prefs.get("theme", DEFAULTS["theme"]),
        "accent": prefs.get("accent_color", DEFAULTS["accent_color"]),
        "radius": prefs.get("border_radius", DEFAULTS["border_radius"]),
        "palettes": {
            "light": {k: LIGHT_TOKENS[k] for k in pick},
            "dark": {k: DARK_TOKENS[k] for k in pick},
        },
    }


def passkey_flow(
    *,
    mode: str,
    options: dict[str, Any] | None = None,
    expected_origin: str = "",
    key: str,
    rp_id: str = "",
    credential_id: str = "",
) -> Any:
    """Run a passkey registration or authentication ceremony in the browser.

    ``mode="signal_unknown"`` is headless: it tells the browser that ``credential_id`` is no
    longer known to the server so it can drop the stale passkey from the user's device.
    """
    if mode not in _MODES:
        raise ValueError("Unsupported passkey ceremony.")
    component = components.declare_component(
        "jira_support_library_passkey_flow",
        path=str(Path(__file__).with_name("passkey_component")),
    )
    return component(
        mode=mode,
        options=options or {},
        expected_origin=expected_origin,
        rp_id=rp_id,
        credential_id=credential_id,
        theme=_theme(),
        key=key,
        default=None,
    )
