"""Admin Settings: one page whose sections are filtered by the signed-in user's role."""

from __future__ import annotations

import logging
from typing import Callable

import streamlit as st

from auth import allowed
from components.cards import page_header

logger = logging.getLogger(__name__)


# Imports are inside the functions so only the selected section is loaded.
def _content(user) -> None:
    from views import admin_panel

    admin_panel.render(user, embedded=True)


def _security(user) -> None:
    from views import security_admin

    security_admin.render(user, embedded=True)


def _audit(user) -> None:
    from views.admin_panel import render_audit_section
    from views.bulk_jira import render_bulk_log

    render_audit_section(user)
    st.markdown("#### Bulk Jira comments")
    st.caption(
        "Every bulk run by every user: who posted, to which tickets, and what failed."
    )
    render_bulk_log(user, everyone=True, limit=50)


def _jira(user) -> None:
    from views.jira_admin import render_jira_admin

    render_jira_admin(user)


def _health(user) -> None:
    from views import health

    health.render(user)


# (label, role check, renderer). Order here is the order on screen.
# (label, permission in auth.PERMISSIONS, renderer)
def _branding(user) -> None:
    from views.admin_branding import render as render_branding

    render_branding(user)


SECTIONS: tuple[tuple[str, str, Callable], ...] = (
    ("Content & users", "manage_content", _content),
    ("Security & SMTP", "manage_security", _security),
    ("Audit & logs", "view_audit", _audit),
    ("Jira", "manage_jira", _jira),
    ("Branding", "manage_branding", _branding),
)

_STATE_KEY = "admin_settings_section"


# Icon (SVG name), Material icon for the nav button, and a one-line description per section.
_META: dict[str, tuple[str, str, str]] = {
    "Content & users": ("users", ":material/group:", "Projects, libraries, access and people"),
    "Security & SMTP": ("shield", ":material/shield:", "Sign-in policy, sessions and outgoing email"),
    "Audit & logs": ("list", ":material/list_alt:", "Who changed what, and the bulk comment history"),
    "Jira": ("link", ":material/link:", "Jira connection, transition labels and chains"),
    "Health": ("activity", ":material/monitor_heart:", "Database, Jira and background sender status"),
    "Branding": ("palette", ":material/palette:", "Company name and logo shown to every user"),
}


def _section_head(label: str) -> None:
    from components.icons import svg
    from html import escape

    icon, _mat, desc = _META.get(label, ("layers", "", ""))
    st.markdown(
        '<div class="jsl-settings-head">'
        f'<span class="jsl-settings-head-icon">{svg(icon, size=22)}</span>'
        f'<div><h2>{escape(label)}</h2><p>{escape(desc)}</p></div></div>',
        unsafe_allow_html=True,
    )


def render(user) -> None:
    from utils import panel_state as ps
    from views.side_panel import ADMIN_VIEWS

    page_header("Admin settings", "Manage the library, access, security and integrations.")
    visible = {
        label: (permission, render_fn)
        for label, permission, render_fn in SECTIONS
        if allowed(user.role, permission)
    }
    if not visible:
        st.warning("You do not have access to admin settings.")
        return
    labels = [label for label in ADMIN_VIEWS if label in visible] or list(visible)
    selected = ps.current("admin_settings", labels, labels[0])
    _section_head(selected)
    try:
        visible[selected][1](user)
    except Exception:  # noqa: BLE001
        logger.exception("Admin section %s failed", selected)
        st.error(f"This admin section failed to load ({selected}).")
        st.caption(f"Reference: {st.session_state.get('correlation_id', 'n/a')}")
        st.button("Retry", key="admin_section_retry")  # any click reruns the section
