"""UI for the project calendar: vacation banner, holiday list, and satisfaction scores."""

from __future__ import annotations

from datetime import date
from html import escape

import streamlit as st

from auth import allowed
from components.icons import svg
from services import csat, project_calendar


def banner(project_key: str) -> None:
    """Shown on a library while its owner is away. Informational only: no ticket changes."""
    notice = project_calendar.active_notice(project_key, date.today())
    if not notice:
        return
    st.markdown(
        '<div class="jsl-notice">'
        f'{svg("info", size=18)}'
        f'<div><strong>Owner away until {escape(notice["ends"].strftime("%d %b %Y"))}.</strong> '
        f'{escape(notice["text"])}</div></div>',
        unsafe_allow_html=True,
    )


def admin_panel(user, project) -> None:
    """Managers and admins: vacation notice and holiday calendar, opened from the panel."""
    if not allowed(user.role, "edit"):
        return
    library_settings_dialog(user, project)


@st.dialog("Library settings", width="large")
def library_settings_dialog(user, project) -> None:
    notice = project_calendar.get_notice(project.key) or {}
    text = st.text_input(
        "Banner message",
        value=notice.get("text", ""),
        max_chars=project_calendar.MAX_NOTICE,
        key=f"vac_text_{project.id}",
    )
    c1, c2 = st.columns(2)
    starts = c1.date_input("From", value=notice.get("starts", date.today()), key=f"vac_from_{project.id}")
    ends = c2.date_input("Until", value=notice.get("ends", date.today()), key=f"vac_to_{project.id}")
    save_col, clear_col = st.columns(2)
    if save_col.button(" ", icon=":material/save:", help="Save banner", key=f"vac_save_{project.id}", type="primary"):
        try:
            project_calendar.set_notice(project.key, text, starts, ends, user_id=user.id)
            st.toast("Vacation notice saved")
        except project_calendar.CalendarError as exc:
            st.error(exc.args[0] if exc.args else "That did not save. Check the values and try again.")
    if notice and clear_col.button(" ", icon=":material/close:", help="Remove banner", key=f"vac_clear_{project.id}"):
        project_calendar.clear_notice(project.key, user_id=user.id)
        st.toast("Vacation notice removed")

    st.markdown("**Holidays** (skipped when counting business days for reminders)")
    for h in project_calendar.list_holidays(project.key):
        r1, r2 = st.columns([5, 1], vertical_alignment="center")
        r1.write(f"{h['day'].isoformat()}  {h['name']}")
        if r2.button(" ", icon=":material/delete:", help="Remove holiday", key=f"hol_del_{h['id']}"):
            project_calendar.remove_holiday(h["id"], user_id=user.id)
            st.rerun()
    d1, d2, d3 = st.columns([1.4, 2.4, 0.8], vertical_alignment="bottom")
    day = d1.date_input("Date", value=date.today(), key=f"hol_day_{project.id}")
    name = d2.text_input("Name", key=f"hol_name_{project.id}", max_chars=80)
    if d3.button(" ", icon=":material/add:", help="Add holiday", key=f"hol_add_{project.id}"):
        try:
            project_calendar.add_holiday(project.key, day, name, user_id=user.id)
            st.toast("Holiday added")
            st.rerun()
        except project_calendar.CalendarError as exc:
            st.error(exc.args[0] if exc.args else "That did not save. Check the values and try again.")


def satisfaction_panel(user, ticket_keys: list[str]) -> None:
    """Record a satisfaction score. Only tickets this agent resolved are offered."""
    from services import ticket_resolutions

    mine = [r["ticket_key"] for r in ticket_resolutions.resolved_by(user.id)]
    with st.expander("Customer satisfaction"):
        st.caption("Only the agent who resolved a ticket can record its score.")
        if not mine:
            st.caption("You have no resolved tickets yet. Resolve a ticket from the dialog to see it here.")
            project_key = ""
        else:
            key = st.selectbox("Resolved ticket", mine, key=f"csat_pick_{user.id}")
            project_key = key.split("-", 1)[0].upper()
            score = st.pills("Score", [1, 2, 3, 4, 5], default=5, key=f"csat_score_{user.id}")
            reason = ""
            if score is not None and int(score) <= csat.LOW_SCORE:
                reason = st.selectbox(
                    "Why was the score low?",
                    list(csat.REASONS),
                    format_func=lambda c: csat.REASONS[c],
                    key=f"csat_reason_{user.id}",
                )
            if mine and st.button(" ", icon=":material/event:", help="Schedule a check-in in 3 business days",
                                  key=f"csat_checkin_{user.id}"):
                from services import followups

                holidays = project_calendar.holiday_dates(project_key) if project_key else []
                due = followups.schedule_checkin(user.id, key, today=date.today(), holidays=holidays)
                st.toast(f"Check-in set for {due.isoformat()}")
            if mine and st.button(" ", icon=":material/check:", help="Record score", key=f"csat_save_{user.id}"):
                try:
                    csat.record_csat(user.id, key, project_key, int(score or 0), reason)
                    st.toast("Score recorded")
                except csat.CsatError as exc:
                    st.error(exc.args[0] if exc.args else "That did not save. Check the values and try again.")
        summary = csat.summary(project_key or None)
        st.caption(
            f"Last 30 days: {summary['count']} scores"
            + (f", average {summary['average']} / 5" if summary["average"] else "")
        )
        for code, label in csat.REASONS.items():
            if summary["reasons"].get(code):
                st.caption(f"{label}: {summary['reasons'][code]}")


def dashboard_banners(user) -> None:
    """Banners for every library the user can see that is in a vacation window."""
    from database import Project, SessionLocal
    from services.project_access import visible_project_ids

    ids = visible_project_ids(user.id, user.role)
    with SessionLocal() as db:
        projects = db.query(Project).filter(Project.is_deleted.is_(False)).all()
        keys = [p.key for p in projects if ids is None or p.id in ids]
    for key in keys:
        banner(key)
