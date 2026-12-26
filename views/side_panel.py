"""Context panel (second sidebar section): the views and actions of the current page.

Everything the panel shows is a view or action that exists in the application. Views write
their selection through utils/panel_state, and actions call the same functions the pages used.
"""

from __future__ import annotations

import json
from html import escape

import streamlit as st

from auth import allowed
from components.icons import svg
from utils import panel_state as ps
from utils.navigation import (
    PAGE_ADMIN_SETTINGS,
    PAGE_HOME,
    PAGE_PROJECT,
    PAGE_WORKSPACE,
    goto,
)

# Views per page. The first entry is the default view.
DASHBOARD_VIEWS = ("Overview", "My queue", "Unassigned", "Aging", "Waiting on customer")
SUPPORT_VIEWS = ("Announcements", "Submit Feedback")
SUPPORT_ADMIN_VIEW = "Admin Tools"
AI_VIEWS = ("Generate from ticket", "Rewrite / tone", "Translate · Grammar · Summarize")
SETTINGS_VIEWS = ("Appearance", "Profile", "Integrations")
ADMIN_VIEWS = ("Content & users", "Security & SMTP", "Audit & logs", "Jira", "Branding")


def _view_button(
    page: str, label: str, icon: str, selected: str, *, count: int | None = None
) -> None:
    text = label if count is None else f"{label} ({count})"
    st.button(
        text,
        key=f"pnl_{page}_"
        + "".join(ch if ch.isalnum() else "_" for ch in label.lower()),
        icon=icon,
        width="stretch",
        type="primary" if selected == label else "tertiary",
        on_click=ps.select,
        args=(page, label),
    )


def _header(title: str | None, subtitle: str | None, icon: str) -> None:
    if title:
        st.markdown(
            '<div class="jsl-panel-head">'
            f'<span class="jsl-panel-head-icon">{svg(icon, size=20)}</span>'
            f'<div><div class="jsl-panel-head-title">{escape(title)}</div>'
            f'<div class="jsl-panel-head-sub">{escape(subtitle or "")}</div></div></div>',
            unsafe_allow_html=True,
        )
    else:
        from services.branding_service import get_branding

        brand = get_branding()
        mark = (
            f'<img src="{brand.logo_uri}" alt="" style="height:30px;max-width:44px;object-fit:contain"/>'
            if brand.logo_uri
            else svg("logo", size=30)
        )
        st.markdown(
            '<div class="jsl-sb-brand"><div class="jsl-brand-logo">' + mark + "</div>"
            f'<div><div class="jsl-sb-title">{escape(brand.name)}</div>'
            '<div class="jsl-sb-sub">IT Operations · Enterprise Support Platform</div></div></div>',
            unsafe_allow_html=True,
        )


def _label(text: str) -> None:
    st.markdown(
        f'<div class="jsl-sb-label">{escape(text)}</div>', unsafe_allow_html=True
    )


# --------------------------------------------------------------------------- #
# Per-page sections
# --------------------------------------------------------------------------- #
def _home(user) -> None:
    from sqlalchemy import select

    from database import Project, SessionLocal
    from services.project_access import visible_project_ids
    from services.workspace_service import pinned_project_ids

    _header(None, None, "book")
    ids = visible_project_ids(user.id, user.role)
    pinned = set(pinned_project_ids(user.id))
    with SessionLocal() as db:
        rows = db.scalars(
            select(Project)
            .where(Project.is_deleted.is_(False))
            .order_by(Project.sort_order, Project.id)
        ).all()
    rows = [p for p in rows if ids is None or p.id in ids]
    rows.sort(key=lambda p: (p.id not in pinned,))
    _label("Libraries")
    for p in rows:
        if st.button(
            p.name,
            key=f"pnl_home_{p.id}",
            icon=":material/folder:",
            width="stretch",
            type="tertiary",
            help=p.key,
        ):
            goto(PAGE_PROJECT, project_id=p.id)


def _project(user) -> None:
    from sqlalchemy import func, select

    from database import Category, Project, Response, SessionLocal

    project_id = st.session_state.get("project_id")
    if project_id is None:
        _header(None, None, "book")
        return
    with SessionLocal() as db:
        project = db.get(Project, project_id)
        if project is None or project.is_deleted:
            _header(None, None, "book")
            return
        categories = db.scalars(
            select(Category)
            .where(Category.project_id == project_id)
            .order_by(Category.sort_order, Category.id)
        ).all()
        counts = dict(
            db.execute(
                select(Response.category_id, func.count(Response.id))
                .join(Category, Category.id == Response.category_id)
                .where(Category.project_id == project_id)
                .group_by(Response.category_id)
            ).all()
        )
        total = sum(counts.values())
    _header(project.name, f"Library · {project.key}", "tools")

    active_filter = st.session_state.get("category_filter")
    _label("Categories")
    st.button(
        "All categories",
        key="pnl_cat_all",
        icon=":material/list:",
        width="stretch",
        type="primary" if not active_filter else "tertiary",
        help=_responses(total),
        on_click=_set_category,
        args=(None,),
    )
    children: dict[int, list] = {}
    for cat in categories:
        if cat.parent_id:
            children.setdefault(cat.parent_id, []).append(cat)
    known = {c.id for c in categories}
    tops = [c for c in categories if not c.parent_id or c.parent_id not in known]
    for top in tops:
        st.button(
            top.name,
            key=f"pnl_cat_{top.id}",
            icon=":material/folder:",
            width="stretch",
            type="primary" if active_filter == top.id else "tertiary",
            help=_responses(counts.get(top.id, 0)),
            on_click=_set_category,
            args=(top.id,),
        )
        for kid in children.get(top.id, []):
            with st.container(key=f"catchild_{kid.id}"):
                st.button(
                    kid.name,
                    key=f"pnl_cat_{kid.id}",
                    icon=":material/subdirectory_arrow_right:",
                    width="stretch",
                    type="primary" if active_filter == kid.id else "tertiary",
                    help=_responses(counts.get(kid.id, 0)),
                    on_click=_set_category,
                    args=(kid.id,),
                )

    _label("Actions")
    if allowed(user.role, "create") and st.button(
        "Add response",
        key="pnl_act_add",
        icon=":material/add:",
        width="stretch",
        type="tertiary",
    ):
        from views.project_view import add_response_dialog

        add_response_dialog(user.id, user.role, project.id)

    from config import JIRA_BASE_URL, JIRA_ENABLED

    if (
        JIRA_ENABLED
        and JIRA_BASE_URL
        and st.button(
            "Bulk comment",
            key="pnl_act_bulk",
            icon=":material/campaign:",
            width="stretch",
            type="tertiary",
        )
    ):
        from views.bulk_jira import bulk_comment_dialog

        bulk_comment_dialog(user, project)

    from services.content_service import export_project_payload

    payload = export_project_payload(project.id) or {}
    st.download_button(
        "Export JSON",
        icon=":material/download:",
        data=json.dumps(payload, ensure_ascii=False, indent=2),
        file_name=f"{project.key}_library.json",
        mime="application/json",
        width="stretch",
        type="tertiary",
        key="pnl_act_export",
    )
    if allowed(user.role, "import"):
        from views.project_view import render_import_panel

        with st.expander("Import JSON", icon=":material/upload:"):
            render_import_panel(user, project)
    if allowed(user.role, "edit") and st.button(
        "Library settings",
        key="pnl_act_settings",
        icon=":material/settings:",
        width="stretch",
        type="tertiary",
    ):
        from views.project_calendar_ui import library_settings_dialog

        library_settings_dialog(user, project)


def _responses(n: int) -> str:
    return "1 response" if n == 1 else f"{n} responses"


def _set_category(category_id) -> None:
    if category_id is None:
        st.session_state.pop("category_filter", None)
    else:
        st.session_state["category_filter"] = category_id


def _dashboard(user) -> None:
    from services import waiting_queue as wq

    _header(None, None, "grid")
    _label("Views")
    selected = ps.current("dashboard", DASHBOARD_VIEWS, DASHBOARD_VIEWS[0])
    icons = {
        "Overview": ":material/dashboard:",
        "My queue": ":material/inbox:",
        "Unassigned": ":material/person_off:",
        "Aging": ":material/schedule:",
        "Waiting on customer": ":material/hourglass_empty:",
    }
    waiting = len(wq.list_waiting(user.id))
    for label in DASHBOARD_VIEWS:
        _view_button(
            "dashboard",
            label,
            icons[label],
            selected,
            count=waiting if label == "Waiting on customer" else None,
        )


def _workspace(user) -> None:
    from utils.navigation import WORKSPACE_TAB_FAVORITES, WORKSPACE_TAB_SEARCH

    TAB_LABELS = {
        WORKSPACE_TAB_SEARCH: "Global search",
        WORKSPACE_TAB_FAVORITES: "Favorites",
    }

    _header(None, None, "star")
    _label("Workspace")
    current = st.session_state.get("workspace_tab_radio", WORKSPACE_TAB_FAVORITES)
    for key, icon in (
        (WORKSPACE_TAB_FAVORITES, ":material/star:"),
        (WORKSPACE_TAB_SEARCH, ":material/search:"),
    ):
        if st.button(
            TAB_LABELS.get(key, key),
            key=f"pnl_ws_{key}",
            icon=icon,
            width="stretch",
            type="primary" if current == key else "tertiary",
        ):
            goto(PAGE_WORKSPACE, workspace_tab=key)


def _notifications(user) -> None:
    _header(None, None, "bell")
    _label("Notifications")
    st.button(
        "Unread",
        key="pnl_notif_unread",
        icon=":material/mark_email_unread:",
        width="stretch",
        type="primary",
    )


def _whats_new(user) -> None:
    _header(None, None, "sparkles")
    _label("Release notes")
    st.button(
        "This release",
        key="pnl_whatsnew",
        icon=":material/new_releases:",
        width="stretch",
        type="primary",
    )


def _support(user) -> None:
    _header(None, None, "headset")
    _label("Support")
    views = list(SUPPORT_VIEWS)
    if user.role in ("admin", "superadmin"):
        views.append(SUPPORT_ADMIN_VIEW)
    selected = ps.current("support", views, views[0])
    icons = {
        "Announcements": ":material/campaign:",
        "Submit Feedback": ":material/rate_review:",
        SUPPORT_ADMIN_VIEW: ":material/admin_panel_settings:",
    }
    for label in views:
        _view_button("support", label, icons[label], selected)


def _ai(user) -> None:
    _header(None, None, "bot")
    _label("Assistant")
    selected = ps.current("ai", AI_VIEWS, AI_VIEWS[0])
    icons = {
        AI_VIEWS[0]: ":material/auto_awesome:",
        AI_VIEWS[1]: ":material/edit_note:",
        AI_VIEWS[2]: ":material/translate:",
    }
    for label in AI_VIEWS:
        _view_button("ai", label, icons[label], selected)


def _settings(user) -> None:
    _header(None, None, "tune")
    _label("Settings")
    selected = ps.current("settings", SETTINGS_VIEWS, SETTINGS_VIEWS[0])
    icons = {
        "Appearance": ":material/palette:",
        "Profile": ":material/person:",
        "Integrations": ":material/link:",
    }
    for label in SETTINGS_VIEWS:
        _view_button("settings", label, icons[label], selected)


def _admin_sections(user, *, from_other_page: bool) -> None:
    _header(None, None, "admin_panel_settings")
    _label("Admin")
    selected = ps.current("admin_settings", ADMIN_VIEWS, ADMIN_VIEWS[0])
    icons = {
        "Content & users": ":material/group:",
        "Security & SMTP": ":material/shield:",
        "Audit & logs": ":material/list_alt:",
        "Jira": ":material/link:",
        "Branding": ":material/palette:",
    }
    for label in ADMIN_VIEWS:
        if not from_other_page:
            _view_button("admin_settings", label, icons[label], selected)
        elif st.button(
            label,
            key=f"pnl_admin_jump_{label}",
            icon=icons[label],
            width="stretch",
            type="tertiary",
        ):
            ps.select("admin_settings", label)
            goto(PAGE_ADMIN_SETTINGS)


def render_panel(user, page: str) -> None:
    """Fill the sidebar with the sections of the current page."""
    from utils.navigation import (
        PAGE_AI,
        PAGE_DASHBOARD,
        PAGE_HEALTH,
        PAGE_NOTIFICATIONS,
        PAGE_SETTINGS,
        PAGE_SUPPORT,
        PAGE_WHATS_NEW,
        PAGE_WORKSPACE,
    )

    if page == PAGE_HOME:
        _home(user)
    elif page == PAGE_PROJECT:
        _project(user)
    elif page == PAGE_DASHBOARD:
        _dashboard(user)
    elif page == PAGE_WORKSPACE:
        _workspace(user)
    elif page == PAGE_NOTIFICATIONS:
        _notifications(user)
    elif page == PAGE_WHATS_NEW:
        _whats_new(user)
    elif page == PAGE_SUPPORT:
        _support(user)
    elif page == PAGE_AI:
        _ai(user)
    elif page == PAGE_SETTINGS:
        _settings(user)
    elif page == PAGE_ADMIN_SETTINGS:
        _admin_sections(user, from_other_page=False)
    elif page == PAGE_HEALTH:
        _admin_sections(user, from_other_page=True)
    else:
        _header(None, None, "logo")
