"""My Dashboard - the signed-in user's open Jira issues: overview charts, queue, unassigned and aging."""

from __future__ import annotations

import logging
import re
from collections import Counter
from datetime import datetime, timezone

import pandas as pd
import plotly.express as px
import streamlit as st

from auth import allowed
from components.cards import page_header
from config import JIRA_BASE_URL
from services import jira_service
from services.jira_service import JiraError
from services.preference_service import DEFAULTS
from services.rate_limit import RateLimitExceeded, limit_sensitive_api
from services.sla_utils import issue_badges
from utils.errors import safe_message
from utils.navigation import PAGE_SETTINGS, goto
from utils import panel_state as ps

logger = logging.getLogger(__name__)

_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,15}-\d{1,8}$")
_STALE_DAYS = 14
_TOP_N_PROJECTS = 12
_REFRESH_AFTER_MIN = 10  # show a "data is old" hint after this long
_BADGE_TEXT = {"overdue": "Overdue", "due_soon": "Due soon", "stale": "Stale", "aging": "Aging"}
_BADGE_WEIGHT = {"overdue": 100, "due_soon": 50, "stale": 10, "aging": 5}
_BADGE_HELP = {
    "overdue": "Past its due date.",
    "due_soon": "Due within 2 days.",
    "stale": f"No update for {_STALE_DAYS}+ days.",
    "aging": "No update for a week, or open for 30+ days.",
}
_PRIORITY_RANK = {"Highest": 0, "High": 1, "Medium": 2, "Low": 3, "Lowest": 4, "Unset": 5}
# Semantic colours (status, not branding) for the SLA donut.
_RED, _AMBER, _GREEN = "#dc2626", "#d97706", "#16a34a"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _safe_text(v, limit: int = 120) -> str:
    s = str(v or "")
    s = re.sub(r"[\x00-\x08\x0b-\x1f]", "", s)
    s = re.sub(r"[\[\]<>`]", "", s)
    return s[:limit]


def _valid_key(k: str) -> bool:
    return bool(_KEY_RE.match((k or "").strip().upper()))


def _jira_url(key: str) -> str | None:
    if not _valid_key(key) or not JIRA_BASE_URL:
        return None
    return f"{JIRA_BASE_URL.rstrip('/')}/browse/{key}"


def _badges(it: dict) -> list[str]:
    try:
        return list(issue_badges(it) or [])
    except Exception:  # noqa: BLE001 - a bad date on one issue must not break the page
        logger.debug("issue_badges failed for %s", it.get("key"), exc_info=True)
        return []


def urgency_score(issue: dict) -> int:
    """Higher = more urgent. Used as the primary sort key."""
    return sum(_BADGE_WEIGHT.get(b, 0) for b in _badges(issue))


def _enrich(issues: list[dict]) -> list[dict]:
    """Attach badge codes, readable flags and an urgency score without mutating the input."""
    out = []
    for it in issues:
        codes = _badges(it)
        out.append(
            {
                **it,
                "_badges": codes,
                "_flags": [_BADGE_TEXT.get(c, c) for c in codes],
                "_urgency": sum(_BADGE_WEIGHT.get(c, 0) for c in codes),
            }
        )
    return out


def _scheme() -> str:
    """'dark' or 'light' for chart colours (our dark mode is CSS, so Streamlit's own theme can't be trusted)."""
    prefs = st.session_state.get("user_preferences") or DEFAULTS
    theme = prefs.get("theme", DEFAULTS["theme"])
    if theme in ("light", "dark"):
        return theme
    try:  # "system": the browser's colour scheme is what our CSS follows too
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:  # noqa: BLE001
        return "light"


def _accent() -> str:
    prefs = st.session_state.get("user_preferences") or DEFAULTS
    return str(prefs.get("accent_color") or DEFAULTS["accent_color"])


def _show(fig, height: int = 300) -> None:
    fig.update_layout(
        template="plotly_dark" if _scheme() == "dark" else "plotly_white",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin={"l": 8, "r": 8, "t": 28, "b": 8},
        height=height,
        legend_title_text="",
        font={"family": "DM Sans, Segoe UI, sans-serif"},
    )
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def _load_queue(user, max_n: int, include_unassigned: bool) -> list[dict] | None:
    """Fetch the queue. Returns None on failure so a failed load is never cached as 'empty'."""
    try:
        limit_sensitive_api(user.id, "my_queue")
        with st.spinner("Loading your Jira queue…"):
            return (
                jira_service.fetch_my_queue(
                    user.id, max_results=int(max_n), include_unassigned=include_unassigned
                )
                or []
            )
    except RateLimitExceeded as exc:
        st.warning(safe_message(exc))
    except JiraError as exc:
        st.error(safe_message(exc))
    except Exception:  # noqa: BLE001
        logger.exception("My queue load failed")
        st.error("Could not load your queue. Check your Jira connection in Personal settings.")
    return None


def _queue_tickets(keys: list[str]) -> None:
    """Remember tickets so the next Jira action dialog opens on them."""
    keys = list(dict.fromkeys(k for k in keys if _valid_key(k)))
    if not keys:
        return
    queued = st.session_state.get("mq_prefill_queue") or []
    st.session_state["mq_prefill_queue"] = queued + [k for k in keys if k not in queued]
    st.session_state["mq_prefill_ticket"] = keys[-1]
    st.toast(f"Queued {len(keys)} ticket(s)")
    st.rerun()


def _minutes_since(moment: datetime) -> int:
    return int((datetime.now(timezone.utc) - moment).total_seconds() // 60)


def _days_since(it: dict) -> int | None:
    for k in ("updated", "updated_at", "last_updated"):
        v = it.get(k)
        if not v:
            continue
        ts = pd.to_datetime(v, utc=True, errors="coerce")
        if not pd.isna(ts):
            return max(0, int((pd.Timestamp.now("UTC") - ts).days))
    return None


def _queue_frame(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Key": _jira_url(it.get("key") or "") or (it.get("key") or ""),
                "Summary": _safe_text(it.get("summary"), 160),
                "Status": it.get("status") or "",
                "Type": it.get("issuetype") or "",
                "Priority": it.get("priority") or "",
                "Due": it.get("duedate") or "",
                "Flags": ", ".join(it.get("_flags") or []),
            }
            for it in rows
        ],
        columns=["Key", "Summary", "Status", "Type", "Priority", "Due", "Flags"],
    )


_TABLE_CONFIG = {
    "Key": st.column_config.LinkColumn("Key", display_text=r"/browse/([A-Za-z0-9_-]+)$", width="small"),
    "Summary": st.column_config.TextColumn("Summary", width="large"),
    "Due": st.column_config.TextColumn("Due", width="small"),
}


# ---------------------------------------------------------------------------
# render
# ---------------------------------------------------------------------------
def render(user) -> None:
    page_header("My Dashboard")
    from views import project_calendar_ui

    project_calendar_ui.dashboard_banners(user)
    from views import waiting_panel

    waiting_panel.digest(user)
    st.caption("Your open Jira issues across all projects. Connect Jira under Personal settings if this is empty.")

    # ---- controls ----
    c1, c2, c3, c4 = st.columns([1, 1.4, 1.6, 3], vertical_alignment="center")
    refresh = c1.button("Refresh", key=f"mq_refresh_{user.id}", icon=":material/refresh:", width="stretch")
    max_n = c2.selectbox("Max issues", [25, 50, 100, 150, 200], index=2, key=f"mq_max_{user.id}")
    show_unassigned = c3.toggle("Include unassigned", value=False, key=f"mq_unassigned_{user.id}")

    queued = st.session_state.get("mq_prefill_queue") or []
    if queued:
        c4.caption(f"{len(queued)} ticket(s) queued for the next Jira action. Last: {_safe_text(queued[-1], 20)}")
        if c4.button("Clear queue", key=f"mq_clear_q_{user.id}", type="tertiary"):
            st.session_state["mq_prefill_queue"] = []
            st.rerun()

    cache_key = f"my_queue_{user.id}_{max_n}_{show_unassigned}"
    if refresh or cache_key not in st.session_state:
        for k in [k for k in st.session_state if k.startswith(f"my_queue_{user.id}_") and k != cache_key]:
            del st.session_state[k]  # drop caches for other settings
        loaded = _load_queue(user, max_n, show_unassigned)
        if loaded is not None:
            st.session_state[cache_key] = {"issues": loaded, "at": datetime.now(timezone.utc)}
    cached = st.session_state.get(cache_key) or {}
    issues = _enrich(cached.get("issues") or [])
    loaded_at = cached.get("at")

    if loaded_at:
        minutes = _minutes_since(loaded_at)
        text = "Updated just now" if minutes < 1 else f"Updated {minutes} min ago"
        c4.caption(text + (". Consider refreshing." if minutes >= _REFRESH_AFTER_MIN else ""))

    if not issues:
        st.info("No open issues to show. Either nothing is assigned to you, or Jira is not connected.")
        if st.button("Open Jira settings", key=f"mq_goto_{user.id}", icon=":material/settings:"):
            goto(PAGE_SETTINGS)
        # Waiting tickets are tracked locally, so this queue stays useful without a live Jira feed.
        from views import waiting_panel

        st.subheader("Waiting on customer")
        waiting_panel.render(user, [])
        return

    dash = jira_service.aggregate_queue_dashboard(issues) or {}

    # ---- KPIs ----
    def count(code: str) -> int:
        return sum(1 for it in issues if code in it["_badges"])

    kpis = [
        ("Open issues", len(issues), None),
        ("Overdue", count("overdue"), _BADGE_HELP["overdue"]),
        ("Due soon", count("due_soon"), _BADGE_HELP["due_soon"]),
        ("Stale", count("stale"), _BADGE_HELP["stale"]),
        ("Unassigned", sum(1 for it in issues if not it.get("assignee")), "Open issues nobody owns yet."),
        ("Projects", len({it.get("project_key") or "" for it in issues}), None),
    ]
    for col, (label, value, help_text) in zip(st.columns(len(kpis)), kpis):
        col.metric(label, value, help=help_text, border=True)

    from views.side_panel import DASHBOARD_VIEWS

    _view = ps.current("dashboard", DASHBOARD_VIEWS, DASHBOARD_VIEWS[0])
    if _view == "Waiting on customer":
        from views import waiting_panel

        waiting_panel.render(user, issues)

    # ======================================================================= overview
    if _view == "Overview":
        left, right = st.columns(2)
        n_over, n_soon = count("overdue"), count("due_soon")
        with left:
            st.markdown("##### SLA health")
            sla = pd.DataFrame(
                {
                    "Status": ["Overdue", "Due soon", "Healthy"],
                    "Count": [n_over, n_soon, max(len(issues) - n_over - n_soon, 0)],
                }
            )
            _show(
                px.pie(
                    sla, names="Status", values="Count", hole=0.6, color="Status",
                    color_discrete_map={"Overdue": _RED, "Due soon": _AMBER, "Healthy": _GREEN},
                )
            )
        with right:
            st.markdown("##### Due dates")
            due = dash.get("due_buckets") or {}
            if due:
                ddf = pd.DataFrame({"Bucket": list(due), "Issues": list(due.values())})
                _show(px.bar(ddf, x="Bucket", y="Issues", color_discrete_sequence=[_accent()]))
            else:
                st.caption("No due-date data.")

        st.markdown("##### Issues by project and status")
        flat = dash.get("flat_project_status") or []
        if flat and {"project", "status", "count"}.issubset(flat[0].keys()):
            df = pd.DataFrame(flat)
            totals = df.groupby("project")["count"].sum().sort_values(ascending=False)
            only_top = len(totals) > _TOP_N_PROJECTS and st.toggle(
                f"Only the top {_TOP_N_PROJECTS} projects", value=True, key=f"mq_top_projects_{user.id}"
            )
            plot_df = df[df["project"].isin(list(totals.index[:_TOP_N_PROJECTS]))] if only_top else df
            kind = (
                st.segmented_control(
                    "Chart", ["Stacked bar", "Treemap", "Table"], default="Stacked bar",
                    key=f"mq_chart_kind_{user.id}", label_visibility="collapsed",
                )
                or "Stacked bar"
            )
            pivot = plot_df.pivot_table(index="project", columns="status", values="count", aggfunc="sum", fill_value=0)
            if kind == "Table":
                st.dataframe(pivot, width="stretch")
                st.download_button(
                    "Download CSV", data=pivot.to_csv().encode(), file_name="my_queue_project_status.csv",
                    mime="text/csv", key=f"mq_dl_ps_{user.id}", icon=":material/download:",
                )
            elif kind == "Treemap":
                _show(px.treemap(plot_df, path=["project", "status"], values="count"), height=360)
            else:
                _show(px.bar(plot_df, x="project", y="count", color="status"), height=340)
        else:
            st.caption("No project or status data.")

        a, b = st.columns(2)
        with a:
            st.markdown("##### Status")
            sc = Counter(it.get("status") or "Unknown" for it in issues)
            _show(
                px.bar(
                    pd.DataFrame({"Status": list(sc), "Issues": list(sc.values())}), x="Issues", y="Status",
                    orientation="h", color_discrete_sequence=[_accent()],
                )
            )
        with b:
            st.markdown("##### Priority")
            pc = Counter(it.get("priority") or "Unset" for it in issues)
            order = sorted(pc, key=lambda p: _PRIORITY_RANK.get(p, 9))
            _show(
                px.bar(
                    pd.DataFrame({"Priority": order, "Issues": [pc[p] for p in order]}), x="Priority", y="Issues",
                    color_discrete_sequence=[_accent()],
                )
            )

        with st.expander("What the flags mean"):
            for code, text in _BADGE_HELP.items():
                st.markdown(f"**{_BADGE_TEXT[code]}** - {text}")

    # ======================================================================= queue
    if _view == "My queue":
        f1, f2, f3, f4 = st.columns(4)
        pick_status = f1.multiselect(
            "Status", sorted({it.get("status") or "Unknown" for it in issues}), key=f"mq_fs_{user.id}"
        )
        pick_type = f2.multiselect(
            "Type", sorted({it.get("issuetype") or "Unknown" for it in issues}), key=f"mq_ft_{user.id}"
        )
        pick_proj = f3.multiselect(
            "Project", sorted({it.get("project_key") or "" for it in issues}), key=f"mq_fp_{user.id}"
        )
        sort_key = f4.selectbox("Sort by", ["Urgency", "Due date", "Priority", "Status", "Key"], key=f"mq_sort_{user.id}")
        only_attention = st.toggle("Only overdue or due soon", key=f"mq_fod_{user.id}")

        def keep(it: dict) -> bool:
            return (
                (not pick_status or (it.get("status") or "Unknown") in pick_status)
                and (not pick_type or (it.get("issuetype") or "Unknown") in pick_type)
                and (not pick_proj or (it.get("project_key") or "") in pick_proj)
                and (not only_attention or "overdue" in it["_badges"] or "due_soon" in it["_badges"])
            )

        shown = [it for it in issues if keep(it)]
        sorters = {
            "Urgency": lambda it: (-it["_urgency"], it.get("key") or ""),
            "Due date": lambda it: (it.get("duedate") or "9999-99-99", -it["_urgency"]),
            "Priority": lambda it: (_PRIORITY_RANK.get(it.get("priority") or "Unset", 9), -it["_urgency"]),
            "Status": lambda it: ((it.get("status") or "").lower(), -it["_urgency"]),
            "Key": lambda it: it.get("key") or "",
        }
        shown.sort(key=sorters[sort_key])
        st.caption(f"{len(shown)} of {len(issues)} issues. Select rows to queue them for the Jira action dialog.")

        if shown:
            frame = _queue_frame(shown)
            event = st.dataframe(
                frame, hide_index=True, width="stretch", column_config=_TABLE_CONFIG,
                on_select="rerun", selection_mode="multi-row", key=f"mq_table_{user.id}",
            )
            picked = [shown[i].get("key") or "" for i in (event.selection.rows if event else [])]
            b1, b2, b3 = st.columns([1.3, 1.3, 3])
            if b1.button(
                f"Queue selected ({len(picked)})", key=f"mq_queue_sel_{user.id}", disabled=not picked,
                icon=":material/playlist_add:", width="stretch",
            ):
                _queue_tickets(picked)
            all_keys = [it.get("key") or "" for it in shown if _valid_key(it.get("key") or "")]
            if b2.button(
                f"Queue all ({len(all_keys)})", key=f"mq_queue_all_{user.id}", disabled=not all_keys,
                icon=":material/playlist_add_check:", width="stretch",
            ):
                _queue_tickets(all_keys)
            b3.download_button(
                "Download CSV", data=frame.to_csv(index=False).encode(), file_name="my_queue.csv", mime="text/csv",
                key=f"mq_dl_queue_{user.id}", icon=":material/download:",
            )
        else:
            st.info("No issues match these filters.")

        if allowed(user.role, "view_audit") and shown:  # raw Jira payloads are for administrators only
            with st.expander("Raw issue payload (administrators)"):
                raw_key = st.selectbox("Issue", [it.get("key") for it in shown], key=f"mq_raw_{user.id}")
                st.json(next((it for it in shown if it.get("key") == raw_key), {}))

    # ======================================================================= unassigned
    if _view == "Unassigned":
        unassigned = [it for it in issues if not it.get("assignee")]
        if not unassigned:
            st.info("No unassigned tickets. Turn on Include unassigned above to load them.")
        else:
            uframe = _queue_frame(sorted(unassigned, key=lambda it: -it["_urgency"]))
            st.dataframe(uframe, hide_index=True, width="stretch", column_config=_TABLE_CONFIG)
            st.download_button(
                "Download CSV", data=uframe.to_csv(index=False).encode(), file_name="my_queue_unassigned.csv",
                mime="text/csv", key=f"mq_dl_unassigned_{user.id}", icon=":material/download:",
            )

    # ======================================================================= aging
    if _view == "Aging":
        st.markdown("##### Time since last update")
        buckets = {"0-2 days": 0, "3-7 days": 0, "8-14 days": 0, "15-30 days": 0, "30+ days": 0}
        rows = []
        for it in issues:
            d = _days_since(it)
            if d is None:
                continue
            label = (
                "0-2 days" if d <= 2 else "3-7 days" if d <= 7 else "8-14 days" if d <= 14
                else "15-30 days" if d <= 30 else "30+ days"
            )
            buckets[label] += 1
            rows.append({"Key": it.get("key"), "Days since update": d, "Status": it.get("status")})
        if rows:
            _show(
                px.bar(
                    pd.DataFrame({"Age": list(buckets), "Issues": list(buckets.values())}), x="Age", y="Issues",
                    color_discrete_sequence=[_accent()],
                )
            )
            st.dataframe(
                pd.DataFrame(rows).sort_values("Days since update", ascending=False), hide_index=True, width="stretch"
            )
        else:
            st.caption("Your Jira payload has no update timestamps.")
