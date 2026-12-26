"""State for the context panel. Each page keeps one selected view in session state.

The panel (sidebar) writes the selection with an on_click callback, and the page reads it
on the same run, so a click shows the chosen view straight away.
"""

from __future__ import annotations

import streamlit as st


def _key(page: str) -> str:
    return f"panel_view_{page}"


def current(page: str, options, default: str) -> str:
    """The selected view for a page, or the default when nothing valid is selected."""
    value = st.session_state.get(_key(page))
    return value if value in list(options) else default


def select(page: str, value: str) -> None:
    st.session_state[_key(page)] = value


def is_selected(page: str, value: str, default: str) -> bool:
    return current(page, [value, default], default) == value
