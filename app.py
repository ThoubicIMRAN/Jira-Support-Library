"""Jira Support Library — application entry point.

Responsibilities:
  - one-time bootstrap (schema, bootstrap admin, seed data)
  - session validation and cookie restore
  - theme tokens (assets/styles.css + per-user preference tokens)
  - top bar, sidebar, page dispatch with RBAC guard and error boundary

All navigation goes through ``utils.navigation.goto``.
"""

from __future__ import annotations

import hmac
import html
import logging
import re
import sys
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import streamlit as st  # noqa: E402
from sqlalchemy import select  # noqa: E402

from auth import allowed, ensure_superadmin  # noqa: E402
from components.cards import initials  # noqa: E402
from components.icons import svg  # noqa: E402
from config import APP_NAME, HEALTH_TOKEN  # noqa: E402
from database import Category, Project, SessionLocal, User, init_db  # noqa: E402
from seed_data import seed_if_empty  # noqa: E402
from services.avatar_service import get_avatar_data_uri  # noqa: E402
from services.cookie_service import delete_session_cookie, get_session_cookie  # noqa: E402
from services.notification_service import unread_count  # noqa: E402
from services.preference_service import (
    DEFAULTS,
    get_preferences,
    preference_css,
    save_preferences,
)  # noqa: E402
from services.session_service import revoke_session, validate_session  # noqa: E402
from utils.logging_config import configure_logging, new_correlation_id  # noqa: E402
from utils.navigation import (  # noqa: E402
    PAGE_ADMIN,
    PAGE_ADMIN_SETTINGS,
    PAGE_AI,
    PAGE_DASHBOARD,
    PAGE_HEALTH,
    PAGE_HOME,
    PAGE_NOTIFICATIONS,
    PAGE_PROFILE,
    PAGE_PROJECT,
    PAGE_SECURITY_ADMIN,
    PAGE_SETTINGS,
    PAGE_SUPPORT,
    PAGE_WHATS_NEW,
    PAGE_WORKSPACE,
    goto,
)
from views import (  # noqa: E402
    admin_panel,
    admin_settings,
    ai_assistant,
    change_password,
    health,
    home,
    login,
    my_dashboard,
    notifications,
    profile,
    project_view,
    security_admin,
    settings,
    support,  # noqa: F401
    whats_new,
    workspace,
)

logger = logging.getLogger(__name__)

st.set_page_config(page_title=APP_NAME, page_icon=":material/menu_book:", layout="wide")
configure_logging()
st.session_state.setdefault("correlation_id", new_correlation_id())

PAGE_RENDERERS = {
    PAGE_HOME: home.render,
    PAGE_PROJECT: project_view.render,
    PAGE_PROFILE: profile.render,
    PAGE_SETTINGS: settings.render,
    PAGE_WORKSPACE: workspace.render,
    PAGE_NOTIFICATIONS: notifications.render,
    PAGE_ADMIN: admin_panel.render,
    PAGE_SECURITY_ADMIN: security_admin.render,
    PAGE_AI: ai_assistant.render,
    PAGE_ADMIN_SETTINGS: admin_settings.render,
    PAGE_HEALTH: health.render,
    PAGE_DASHBOARD: my_dashboard.render,
    PAGE_WHATS_NEW: whats_new.render,
    PAGE_SUPPORT: support.render,
}

BREADCRUMB_LABELS = {
    PAGE_PROJECT: "Project",
    PAGE_PROFILE: "Profile",
    PAGE_WORKSPACE: "Workspace",
    PAGE_NOTIFICATIONS: "Notifications",
    PAGE_SETTINGS: "Settings",
    PAGE_ADMIN: "Administration",
    PAGE_SECURITY_ADMIN: "Security & Messaging",
    PAGE_AI: "AI Assistant",
    PAGE_ADMIN_SETTINGS: "Admin Settings",
    PAGE_HEALTH: "Health",
    PAGE_DASHBOARD: "My Dashboard",
    PAGE_WHATS_NEW: "What's New",
    PAGE_SUPPORT: "Support",
}


def _can_open(role: str, page: str) -> bool:
    if page in (PAGE_ADMIN, PAGE_ADMIN_SETTINGS):
        return allowed(role, "manage_content")
    if page == PAGE_SECURITY_ADMIN:
        return allowed(role, "manage_security")
    return True


@st.cache_data(show_spinner=False, max_entries=8)
def _stylesheet_html(path_str: str) -> str:
    """The stylesheet as one minified <style> block, read from disk once per process.

    Streamlit sends every element again on each rerun, so a smaller block means less data per click.
    """
    text = Path(path_str).read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s*([{};:,>])\s*", r"\1", text)
    return "<style>" + text.strip() + "</style>"


STYLESHEET = APP_DIR / "assets" / "styles.css"


def _inject_tokens(preferences) -> None:
    st.html(preference_css(preferences))


if STYLESHEET.exists():
    st.html(_stylesheet_html(str(STYLESHEET)))
_inject_tokens(DEFAULTS)
# BookBase layout layer: loaded last so its structure rules win; it reads the same tokens,
# so the user's accent, radius and light/dark choice still apply.
BOOKBASE_CSS = APP_DIR / "assets" / "bookbase.css"
if BOOKBASE_CSS.exists():
    st.html(_stylesheet_html(str(BOOKBASE_CSS)))


@st.cache_resource(show_spinner=False)
def _bootstrap_once() -> bool:
    init_db()
    ensure_superadmin()
    seed_if_empty()
    return True


try:
    _bootstrap_once()
except Exception:  # noqa: BLE001
    logger.exception("Application bootstrap failed")
    st.error("The application could not start. Please contact your administrator.")
    st.stop()

_health_param = st.query_params.get("health")
if (
    HEALTH_TOKEN
    and _health_param
    and hmac.compare_digest(str(_health_param), HEALTH_TOKEN)
):
    health.render()
    st.stop()

st.session_state.setdefault("page", PAGE_HOME)


def _load_user(user_id: int) -> User | None:
    with SessionLocal() as db:
        return db.get(User, user_id)


def _force_login(message: str) -> None:
    delete_session_cookie()
    st.session_state.clear()
    st.warning(message)
    login.render()
    st.stop()


def _resolve_user() -> User | None:
    if "session_token" not in st.session_state:
        cookie_token = get_session_cookie()
        if cookie_token:
            st.session_state.session_token = cookie_token

    token = st.session_state.get("session_token")
    known_id = st.session_state.get("user_id")

    if known_id:
        if validate_session(token) != known_id:
            _force_login("Your session expired or was revoked.")
    elif token:
        known_id = validate_session(token)
        if known_id is None:
            _force_login("Your saved session has expired. Please sign in again.")
        st.session_state.user_id = known_id
    else:
        return None

    st.session_state.last_activity = time.time()
    return _load_user(known_id)


user = _resolve_user()
if not user or not user.is_active:
    login.render()
    st.stop()

if user.must_change_password:
    change_password.render(user)
    st.stop()

preferences = st.session_state.get("user_preferences") or get_preferences(user.id)
st.session_state.user_preferences = preferences
_inject_tokens(preferences)


def _sign_out() -> None:
    revoke_session(st.session_state.get("session_token"))
    delete_session_cookie()
    st.session_state.clear()
    st.rerun()


def _toggle_theme() -> None:
    prefs = dict(st.session_state.user_preferences)
    prefs["theme"] = "light" if prefs.get("theme") == "dark" else "dark"
    try:
        st.session_state.user_preferences = save_preferences(user.id, prefs)
    except Exception:  # noqa: BLE001
        st.error("Could not save the theme preference.")
        return
    st.rerun()


def _safe_unread() -> int:
    try:
        return unread_count(user.id)
    except Exception:  # noqa: BLE001
        logger.exception("Could not compute unread notifications")
        return 0


page = st.session_state.get("page", PAGE_HOME)
if page not in PAGE_RENDERERS or not _can_open(user.role, page):
    page = PAGE_HOME
    st.session_state.page = page
unread = _safe_unread()
is_admin_area = allowed(user.role, "manage_content")


def _crumb_label() -> str:
    if page == PAGE_PROJECT and st.session_state.get("project_id") is not None:
        try:
            with SessionLocal() as db:
                project = db.get(Project, st.session_state["project_id"])
            if project and project.name:
                return project.name
        except Exception:  # noqa: BLE001
            logger.exception("Could not load project name for breadcrumb")
    return BREADCRUMB_LABELS.get(page, "")


def _on_search_change() -> None:
    st.session_state["_search_to_home"] = True


def _render_breadcrumb() -> None:
    with st.container(key="crumbs"):
        if page == PAGE_HOME:
            st.markdown(
                '<span class="jsl-crumb-now">Home</span>', unsafe_allow_html=True
            )
            return
        if st.button("Home", key="crumb_home", type="tertiary", icon=":material/home:"):
            goto(PAGE_HOME, clear_project=True)
        label = html.escape(_crumb_label())
        st.markdown(
            f'<span class="jsl-crumb-sep">/</span><span class="jsl-crumb-now" title="{label}">{label}</span>',
            unsafe_allow_html=True,
        )


def _account_header_html(name: str, contact: str, role: str, src: str | None) -> str:
    if src:
        avatar = f'<img class="jsl-acct-avatar" src="{html.escape(src, quote=True)}" alt="Profile photo of {html.escape(name)}" />'
    else:
        avatar = f'<div class="jsl-acct-avatar jsl-acct-avatar-fb">{html.escape(initials(name))}</div>'
    return (
        f'<div class="jsl-acct-head">{avatar}<div class="jsl-acct-name">{html.escape(name)}</div>'
        f'<div class="jsl-acct-mail">{html.escape(contact)}</div><div class="jsl-acct-role">{html.escape(role)}</div></div>'
    )


def _topbar_dynamic_css(src: str | None, unread_count_: int) -> str:
    """Only the per-user bits (photo, badge count) are generated; all styling is in assets/styles.css."""
    rules = []
    if src:  # data URIs are base64, so they cannot break out of url("...")
        rules.append(
            f'.st-key-top_account [data-testid="stPopover"] button {{ background-image: url("{src}") !important; color: transparent; font-size: 0; }}'
        )
    if unread_count_:
        badge = "9+" if unread_count_ > 9 else str(unread_count_)
        rules.append(f'.st-key-top_notifications::after {{ content: "{badge}"; }}')
    return "<style>" + "".join(rules) + "</style>" if rules else ""


def _render_top_bar() -> None:
    name = user.full_name or user.username or "User"
    contact = getattr(user, "email", None) or user.username or ""
    src = get_avatar_data_uri(user.id)
    css = _topbar_dynamic_css(src, unread)
    if css:
        st.html(css)
    with st.container(key="topbar"):
        left, centre, c_bell, c_user = st.columns(
            [1.3, 2.2, 0.16, 0.16], gap="small", vertical_alignment="center"
        )
        with left:
            _render_breadcrumb()
        with centre:
            st.text_input(
                "Search libraries",
                key="global_search",
                placeholder="Search libraries",
                label_visibility="collapsed",
                icon=":material/search:",
                on_change=_on_search_change,
            )
        with c_bell:
            if st.button(
                "Notifications",
                key="top_notifications",
                icon=":material/notifications:",
                help=f"Notifications ({unread} unread)" if unread else "Notifications",
            ):
                goto(PAGE_NOTIFICATIONS)
        with c_user:
            with st.container(key="top_account"):
                # With a photo the label is the name (hidden visually, kept for screen readers).
                with st.popover(name if src else initials(name), width="content"):
                    st.markdown(
                        _account_header_html(name, contact, user.role.title(), src),
                        unsafe_allow_html=True,
                    )
                    if st.button(
                        "Profile",
                        key="nav_profile",
                        icon=":material/person:",
                        width="stretch",
                    ):
                        goto(PAGE_PROFILE)
                    if st.button(
                        "Personal settings",
                        key="nav_settings",
                        icon=":material/settings:",
                        width="stretch",
                    ):
                        goto(PAGE_SETTINGS)
                    if st.button(
                        "Sign out",
                        key="nav_signout",
                        icon=":material/logout:",
                        width="stretch",
                    ):
                        _sign_out()

    # Searching from any other screen jumps to the library list, where the filter applies.
    if (
        st.session_state.pop("_search_to_home", False)
        and page != PAGE_HOME
        and st.session_state.get("global_search")
    ):
        goto(PAGE_HOME, clear_project=True)


from components.shortcuts import install_shortcuts  # noqa: E402
install_shortcuts()
_render_top_bar()


@st.cache_data(ttl=30, show_spinner=False, max_entries=512)
def _replies_waiting(user_id: int) -> bool:
    """Cached for 30 seconds: the red dot does not need a database read on every click."""
    from services import waiting_queue as wq

    return any(r.get("customer_replied_at") for r in wq.list_waiting(user_id))


def _dashboard_has_replies() -> bool:
    """A red dot on My Dashboard when a waiting ticket has a new customer reply."""
    try:
        return _replies_waiting(int(user.id))
    except Exception:  # noqa: BLE001
        logger.exception("Could not read waiting replies for the rail")
        return False


def _render_sidebar() -> None:
    from components.rail import render_mobile_nav, render_rail
    from views.side_panel import render_panel

    render_rail(user, page, unread, _dashboard_has_replies())
    with st.sidebar:
        render_mobile_nav(user, page, unread)  # shown in the mobile drawer only
        render_panel(user, page)


from services.perf import timed  # noqa: E402

with timed("sidebar"):
    _render_sidebar()

_page_start = time.perf_counter()
try:
    with timed(f"page:{page}"):
        PAGE_RENDERERS[page](user)
except Exception:  # noqa: BLE001
    logger.exception("Unhandled error while rendering page %s", page)
    st.error(
        "Something went wrong while loading this page. "
        "Please try again or contact your administrator."
    )
    st.caption(f"Reference: {st.session_state.get('correlation_id', 'n/a')}")
logger.info("page %s rendered in %.0f ms", page, (time.perf_counter() - _page_start) * 1000)

from components.footer import render_footer  # noqa: E402

render_footer()
