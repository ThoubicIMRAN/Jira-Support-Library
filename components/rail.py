"""Icon rail: always visible on desktop, the same on every page, filtered by role.

Icons are Material Symbols because Streamlit buttons render their icons from that set.
Badges are drawn with CSS on the button wrapper, so a count can change without a new widget.
"""

from __future__ import annotations

import streamlit as st

from auth import allowed
from components.icons import svg
from utils.navigation import (
    PAGE_ADMIN_SETTINGS,
    PAGE_AI,
    PAGE_DASHBOARD,
    PAGE_HEALTH,
    PAGE_HOME,
    PAGE_NOTIFICATIONS,
    PAGE_PROFILE,
    PAGE_SETTINGS,
    PAGE_SUPPORT,
    PAGE_WHATS_NEW,
    PAGE_WORKSPACE,
    goto,
)

# (key, label, Material icon, target page, goto kwargs, group)
_PRIMARY = [
    ("home", "Home", ":material/home:", PAGE_HOME, {"clear_project": True}),
    ("workspace", "My Workspace", ":material/star:", PAGE_WORKSPACE, {}),
    ("dashboard", "My Dashboard", ":material/dashboard:", PAGE_DASHBOARD, {"clear_project": True}),
    ("whats_new", "What's New", ":material/new_releases:", PAGE_WHATS_NEW, {"clear_project": True}),
    ("ai", "AI Assistant", ":material/smart_toy:", PAGE_AI, {}),
    ("support", "Support", ":material/support_agent:", PAGE_SUPPORT, {}),
    ("notifications", "Notifications", ":material/notifications:", PAGE_NOTIFICATIONS, {}),
]


def _active_key(page: str) -> str | None:
    for key, _label, _icon, target, _kw in _PRIMARY:
        if target == page:
            return key
    if page == PAGE_PROFILE:
        return "profile"
    if page == PAGE_SETTINGS:
        return "settings"
    if page == PAGE_ADMIN_SETTINGS:
        return "admin_settings"
    if page == PAGE_HEALTH:
        return "health"
    if page == "project":
        return "home"
    return None


def _tooltip_css() -> str:
    """Hover labels as pure CSS: they appear after a short delay and disappear as soon as the pointer leaves."""
    labels = {key: label for key, label, *_ in _PRIMARY}
    labels.update({"admin_settings": "Admin Settings", "health": "Health", "settings": "Settings"})
    rules = []
    for key, label in labels.items():
        rules.append(
            f'.st-key-jsl_rail_{key} button::before{{content:"{label}";position:absolute;left:58px;top:50%;'
            'transform:translateY(-50%);background:#0b1220;color:#ffffff;padding:4px 9px;border-radius:6px;'
            'font-size:12px;font-weight:600;white-space:nowrap;opacity:0;pointer-events:none;'
            'transition:opacity 90ms ease 120ms;z-index:10;}'
            f'.st-key-jsl_rail_{key} button:hover::before{{opacity:1;}}'
        )
    return "<style>" + "".join(rules) + "</style>"


def _badge_css(unread: int, dashboard_dot: bool) -> str:
    rules = []
    if unread:
        rules.append(
            '.st-key-jsl_rail_notifications button::after{content:"%d";position:absolute;top:4px;right:2px;'
            'min-width:16px;height:16px;padding:0 4px;border-radius:999px;background:#ff5630;'
            'color:#fff;font-size:10px;font-weight:700;line-height:16px;text-align:center;}' % min(unread, 99)
        )
    if dashboard_dot:
        rules.append(
            '.st-key-jsl_rail_dashboard button::after{content:"";position:absolute;top:8px;right:8px;'
            'width:8px;height:8px;border-radius:50%;background:#ff5630;}'
        )
    return "<style>" + "".join(rules) + "</style>" if rules else ""


def render_rail(user, page: str, unread: int, dashboard_dot: bool) -> None:
    active = _active_key(page)
    st.html(_tooltip_css())
    badges = _badge_css(unread, dashboard_dot)
    if badges:  # st.html rejects an empty body
        st.html(badges)
    with st.container(key="jsl_rail"):
        st.html(f'<div class="jsl-rail-logo" aria-hidden="true">{svg("logo", size=30)}</div>')
        for key, label, icon, target, kwargs in _PRIMARY:
            if st.button(
                " ",
                key=f"jsl_rail_{key}",
                icon=icon,
                    type="primary" if key == active else "tertiary",
                width="stretch",
            ):
                goto(target, **kwargs)
        st.html('<div class="jsl-rail-spacer"></div>')
        if allowed(user.role, "manage_content") and st.button(
            " ",
            key="jsl_rail_admin_settings",
            icon=":material/admin_panel_settings:",
            type="primary" if active == "admin_settings" else "tertiary",
            width="stretch",
        ):
            goto(PAGE_ADMIN_SETTINGS)
        if allowed(user.role, "view_health") and st.button(
            " ",
            key="jsl_rail_health",
            icon=":material/monitor_heart:",
            type="primary" if active == "health" else "tertiary",
            width="stretch",
        ):
            goto(PAGE_HEALTH)
        if st.button(
            " ",
            key="jsl_rail_settings",
            icon=":material/tune:",
            type="primary" if active == "settings" else "tertiary",
            width="stretch",
        ):
            goto(PAGE_SETTINGS)


def render_mobile_nav(user, page: str, unread: int) -> None:
    """The same views as the rail, as labelled buttons for the mobile drawer (hidden on desktop)."""
    active = _active_key(page)
    with st.container(key="jsl_mobile_nav"):
        st.html('<div class="jsl-sb-label">Views</div>')
        for key, label, icon, target, kwargs in _PRIMARY:
            suffix = f" ({unread})" if key == "notifications" and unread else ""
            if st.button(
                f"{label}{suffix}",
                key=f"jsl_mnav_{key}",
                icon=icon,
                width="stretch",
                type="primary" if key == active else "tertiary",
            ):
                goto(target, **kwargs)
        if allowed(user.role, "manage_content") and st.button(
            "Admin Settings",
            key="jsl_mnav_admin_settings",
            icon=":material/admin_panel_settings:",
            width="stretch",
            type="primary" if active == "admin_settings" else "tertiary",
        ):
            goto(PAGE_ADMIN_SETTINGS)
        if allowed(user.role, "view_health") and st.button(
            "Health",
            key="jsl_mnav_health",
            icon=":material/monitor_heart:",
            width="stretch",
            type="primary" if active == "health" else "tertiary",
        ):
            goto(PAGE_HEALTH)
        if st.button(
            "Settings",
            key="jsl_mnav_settings",
            icon=":material/tune:",
            width="stretch",
            type="primary" if active == "settings" else "tertiary",
        ):
            goto(PAGE_SETTINGS)
    st.divider()
