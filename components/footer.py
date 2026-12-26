"""Footer shown on every page: copyright and the creator's lab credit."""

from __future__ import annotations

from datetime import datetime
from html import escape

import streamlit as st

from config import APP_FOOTER_LAB, APP_FOOTER_OWNER


def footer_html(year: int | None = None) -> str:
    year = year or datetime.now().year
    owner = escape(APP_FOOTER_OWNER)
    lab = escape(APP_FOOTER_LAB)
    return (
        '<div class="jsl-app-footer" role="contentinfo">'
        f"<span>© {year} {owner}. All rights reserved.</span>"
        '<span class="jsl-app-footer-sep" aria-hidden="true">·</span>'
        f"<span>Created by {lab}</span>"
        "</div>"
    )


def render_footer() -> None:
    st.html(footer_html())
