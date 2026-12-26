"""Text area whose paste keeps hyperlinks as Jira wiki links ``[text|url]``.

Browsers put only the visible text on the plain-text clipboard, so a normal
``st.text_area`` loses the URL. This component reads ``text/html`` on paste, converts
each anchor the same way ``template_fields.normalize_hyperlink_paste`` does, and
returns the result to Python. Typing and plain-text paste behave as before.
"""

from __future__ import annotations

from pathlib import Path

import streamlit.components.v1 as components

_COMPONENT_DIR = Path(__file__).resolve().parent / "rich_paste_frontend"
_component = components.declare_component("jsl_rich_paste", path=str(_COMPONENT_DIR))


def rich_paste_text_area(
    label: str,
    *,
    key: str,
    value: str = "",
    height: int = 80,
    placeholder: str = "",
) -> str:
    """Return the current text of the field. Use ``key`` to keep it across reruns."""
    result = _component(
        label=label,
        value=value or "",
        height=int(height),
        placeholder=placeholder or "",
        key=key,
        default=value or "",
    )
    return result if isinstance(result, str) else (value or "")
