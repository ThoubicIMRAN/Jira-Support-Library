"""My Dashboard > Waiting on customer: queue buckets, checklist, reply check and nudges."""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone

import streamlit as st

from services import jira_service
from services import waiting_queue as wq
from utils.errors import log_ignored

logger = logging.getLogger(__name__)

_BUCKET_LABEL = {
    "paused": "Reminders paused",
    "reply": "Customer replied: needs you",
    "reminder_due": "Reminder due today",
    "aged": "Waiting 3+ days",
    "propose_close": "No response: propose close",
    "waiting": "Waiting",
}


def _days(since: datetime) -> int:
    if since.tzinfo is None:
        since = since.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - since).days


def _table_rows(items: list[dict]) -> list[dict]:
    return [
        {
            "Ticket": r["ticket_key"],
            "Waiting (days)": _days(r["waiting_since"]),
            "Still needed": len(wq.outstanding(r["requested"], r["checked"])),
            "Nudges": r["nudge_count"],
            "Next nudge": r["next_nudge_on"] or "Proposed close",
        }
        for r in items
    ]


def _kpis(buckets: dict[str, list[dict]]) -> None:
    total = sum(len(v) for v in buckets.values())
    cards = [
        ("Waiting", total),
        ("Customer replied", len(buckets["reply"])),
        ("Reminder due", len(buckets["reminder_due"])),
        ("Waiting 3+ days", len(buckets["aged"])),
        ("Propose close", len(buckets["propose_close"])),
    ]
    for col, (label, value) in zip(st.columns(len(cards)), cards):
        col.metric(label, value, border=True)


def _check_replies(user, rows: list[dict]) -> str:
    """Read Jira comments for waiting tickets and record any new customer reply."""
    try:
        me = jira_service.my_account_id(user.id)
    except Exception:  # noqa: BLE001 - shown as a safe message
        logger.warning("my_account_id failed", exc_info=True)
        return "Could not reach Jira. Check your Jira connection under Settings."
    found = 0
    failed = 0
    for row in rows[:20]:
        if row.get("customer_replied_at"):
            continue
        try:
            comments = jira_service.list_comments(user.id, row["ticket_key"])
        except Exception:  # noqa: BLE001
            failed += 1
            logger.warning("list_comments failed for %s", row["ticket_key"], exc_info=True)
            continue
        since_iso = row["waiting_since"].isoformat()
        reply_at = wq.new_customer_reply(comments, since_iso=since_iso, my_account_id=me)
        if reply_at:
            wq.mark_replied(user.id, row["ticket_key"], reply_at)
            found += 1
    msg = f"{found} new customer repl{'y' if found == 1 else 'ies'} found."
    if failed:
        msg += f" {failed} ticket(s) could not be read."
    return msg


def _detail(user, key: str, row: dict | None) -> None:
    if row is None:
        st.caption("Mark this ticket as waiting to record what you asked the customer for.")
        asked = st.text_area(
            "What did you ask the customer for? (one item per line)",
            key=f"wt_asked_{user.id}_{key}",
            height=90,
            placeholder="Application log file\nScreenshot of the error\nUser ID",
        )
        if st.button("Mark waiting on customer", key=f"wt_set_{user.id}_{key}", type="primary"):
            try:
                wq.set_waiting(user.id, key, key.split("-")[0], asked.splitlines())
                st.toast("Marked as waiting")
                st.rerun()
            except ValueError:
                st.error("Enter at least one item you asked the customer for.")
        return

    st.markdown("**Missing-info checklist**")
    checked = []
    for i, item in enumerate(row["requested"]):
        if st.checkbox(item, value=item in row["checked"], key=f"wt_chk_{user.id}_{key}_{i}"):
            checked.append(item)
    if st.button("Save checklist", key=f"wt_chk_save_{user.id}_{key}"):
        wq.set_checked(user.id, key, checked)
        st.toast("Checklist saved")
        st.rerun()

    note = st.text_area(
        "Partial answer so far (parked)",
        value=row["parked_note"],
        key=f"wt_park_{user.id}_{key}",
        height=70,
        help="Saved so the next reply does not rediscover what is still missing.",
    )
    if st.button("Save note", key=f"wt_park_save_{user.id}_{key}"):
        wq.park_note(user.id, key, note)
        st.toast("Note saved")

    from services import followups
    from services import reminder_window as rw
    from config import REMINDER_END_HOUR, REMINDER_START_HOUR, REMINDER_TIMEZONE

    paused = row.get("paused", False)
    pause_on = st.checkbox(
        "Pause reminders for this ticket",
        value=paused,
        key=f"wt_pause_{user.id}_{key}",
        help="A paused ticket is never offered for a reminder until you turn this off.",
    )
    if pause_on != paused:
        (followups.pause_reminders if pause_on else followups.resume_reminders)(user.id, key)
        st.rerun()

    inside = rw.in_window(datetime.now(timezone.utc), REMINDER_TIMEZONE, REMINDER_START_HOUR, REMINDER_END_HOUR)
    if inside:
        st.caption(f"Reminder window is open ({REMINDER_START_HOUR:02d}:00–{REMINDER_END_HOUR:02d}:00, {REMINDER_TIMEZONE}).")
    else:
        opens = rw.next_window_start(datetime.now(timezone.utc), REMINDER_TIMEZONE, REMINDER_START_HOUR, REMINDER_END_HOUR)
        st.caption(f"Outside the reminder window. Next opening: {opens:%a %d %b, %H:%M} {REMINDER_TIMEZONE}.")

    _queue_section(user, key, row)
    stage = min(row["nudge_count"] + 1, wq.NUDGE_CAP)
    still = wq.outstanding(row["requested"], row["checked"]) or row["requested"]
    st.markdown(f"**Reminder draft (stage {stage} of {wq.NUDGE_CAP})**")
    st.code(wq.reminder_draft(stage, still), language=None)
    st.caption("Copy this into Jira or your mail client and send it yourself. Nothing is sent automatically.")
    sent = st.checkbox("I sent this reminder", key=f"wt_sent_{user.id}_{key}")
    c1, c2 = st.columns(2)
    if c1.button(
        "Record reminder sent",
        key=f"wt_nudge_{user.id}_{key}",
        disabled=not sent or not inside or pause_on or row["nudge_count"] >= wq.NUDGE_CAP,
    ):
        wq.record_nudge(user.id, key)
        st.toast("Reminder recorded")
        st.rerun()
    if c2.button("Stop waiting", key=f"wt_clear_{user.id}_{key}", type="tertiary"):
        wq.clear_waiting(user.id, key)
        st.rerun()


def _jsm_section(user, issues: list[dict], tracked: set[str]) -> None:
    """Service Desk: tickets whose status means 'waiting for customer' but are not tracked yet."""
    from config import JSM_WAITING_STATUSES

    waiting = [
        i for i in issues
        if (i.get("status") or "") in JSM_WAITING_STATUSES and i.get("key") not in tracked
    ]
    if not waiting:
        return
    st.markdown(f"**Service Desk: waiting for customer, not tracked yet** · {len(waiting)}")
    st.dataframe(
        [{"Ticket": i.get("key"), "Status": i.get("status")} for i in waiting],
        hide_index=True,
        width="stretch",
    )
    key = st.selectbox(
        "Ticket to track",
        [i.get("key") for i in waiting],
        key=f"jsm_pick_{user.id}",
    )
    asked = st.text_area(
        "What are you waiting for from the customer? (one item per line)",
        key=f"jsm_asked_{user.id}",
        height=80,
    )
    if st.button(" ", icon=":material/timer:", help="Start tracking this ticket", key=f"jsm_track_{user.id}"):
        try:
            wq.set_waiting(user.id, key, key.split("-", 1)[0], asked.splitlines())
            st.toast("Tracking started")
            st.rerun()
        except ValueError:
            st.error("Enter at least one item you asked the customer for.")


def _load_rows(user) -> list[dict]:
    from services import followups

    paused = followups.paused_tickets(user.id)
    rows = wq.list_waiting(user.id)
    for r in rows:
        r["paused"] = r["ticket_key"] in paused
    return rows


def digest(user) -> None:
    """One line of counts for the morning: what needs the agent today."""
    from services import csat, followups

    rows = _load_rows(user)
    buckets = wq.bucketize(rows, date.today())
    checkins = followups.due_checkins(user.id, date.today())
    pending = csat.pending_for(user.id)
    cards = [
        ("Customer replied", len(buckets["reply"])),
        ("Reminders due", len(buckets["reminder_due"])),
        ("Check-ins due", len(checkins)),
        ("Scores to record", len(pending)),
    ]
    st.caption("Today")
    for col, (label, value) in zip(st.columns(len(cards)), cards):
        col.metric(label, value, border=True)


def _checkins_section(user) -> None:
    from services import followups

    due = followups.due_checkins(user.id, date.today())
    if not due:
        return
    st.markdown(f"**Check-ins due** · {len(due)}")
    for item in due:
        c1, c2 = st.columns([5, 1], vertical_alignment="center")
        flag = " · overdue" if item["overdue"] else ""
        c1.write(f"{item['ticket_key']}  (due {item['due_on'].isoformat()}{flag})")
        if c2.button(" ", icon=":material/check:", help="Mark check-in done", key=f"ci_done_{item['id']}"):
            followups.complete_checkin(user.id, item["id"])
            st.rerun()


def _queue_section(user, key: str, row: dict) -> None:
    """Queue the reminder for the background sender. The checkbox is the confirmation step."""
    from services import outbox

    stage = min(row["nudge_count"] + 1, wq.NUDGE_CAP)
    still = wq.outstanding(row["requested"], row["checked"]) or row["requested"]
    body = wq.reminder_draft(stage, still)
    confirm = st.checkbox(
        "I have read this reminder and want it posted to the ticket",
        key=f"wt_queue_ok_{user.id}_{key}",
    )
    if st.button(" ", icon=":material/send:", help="Queue reminder for sending",
                 key=f"wt_queue_{user.id}_{key}", disabled=not confirm):
        queued = outbox.enqueue(user.id, key, outbox.KIND_REMINDER, body)
        st.toast("Reminder queued" if queued else "A reminder is already queued for this ticket")


def _stale_section(user, rows: list[dict]) -> None:
    """Waiting for too long: escalate internally, or close as no response (both need confirmation)."""
    from config import STALE_WAITING_DAYS
    from services import outbox

    today = date.today()
    stale = [
        r for r in rows
        if not r.get("customer_replied_at")
        and ((today - r["waiting_since"].date()).days >= STALE_WAITING_DAYS or r["nudge_count"] >= wq.NUDGE_CAP)
    ]
    if not stale:
        return
    st.markdown(f"**Stale: waiting too long** · {len(stale)}")
    for r in stale:
        key = r["ticket_key"]
        still = wq.outstanding(r["requested"], r["checked"]) or r["requested"]
        with st.container(border=True):
            st.markdown(f"**{key}** · waiting since {r['waiting_since']:%d %b} · {r['nudge_count']} reminders")
            ok = st.checkbox("I have reviewed this ticket", key=f"stale_ok_{user.id}_{key}")
            c1, c2 = st.columns(2)
            if c1.button(" ", icon=":material/priority_high:", help="Escalate internally",
                         key=f"stale_esc_{user.id}_{key}", disabled=not ok):
                body = (f"Escalated for follow-up. Waiting on the customer since "
                        f"{r['waiting_since']:%d %b %Y}. Still needed: {', '.join(still)}.")
                outbox.enqueue(user.id, key, outbox.KIND_ESCALATION, body, internal=True)
                st.toast("Escalation queued as an internal note")
            if c2.button(" ", icon=":material/do_not_disturb_on:", help="Close as no response",
                         key=f"stale_close_{user.id}_{key}", disabled=not ok):
                outbox.enqueue(user.id, key, outbox.KIND_NO_RESPONSE, outbox.TEMPLATES[outbox.KIND_NO_RESPONSE])
                wq.clear_waiting(user.id, key, reason="no response, close queued")
                st.toast("Closing message queued. Transition the ticket yourself.")
                st.rerun()


def _outbox_section(user) -> None:
    from services import outbox

    items = [i for i in outbox.list_for_user(user.id, limit=20) if i["status"] == outbox.PENDING]
    if not items:
        return
    st.markdown(f"**Queued for the background sender** · {len(items)}")
    for item in items:
        c1, c2 = st.columns([5, 1], vertical_alignment="center")
        c1.write(f"{item['ticket_key']} · {item['kind']} · from {item['not_before']:%d %b %H:%M} UTC")
        if c2.button(" ", icon=":material/close:", help="Cancel", key=f"ob_cancel_{item['id']}"):
            outbox.cancel(user.id, item["id"])
            st.rerun()


def render(user, issues: list[dict]) -> None:
    rows = _load_rows(user)
    _jsm_section(user, issues, {r["ticket_key"] for r in rows})
    buckets = wq.bucketize(rows, date.today())
    _kpis(buckets)
    _checkins_section(user)
    _stale_section(user, rows)
    _outbox_section(user)

    if st.button("Check for customer replies", key=f"wt_check_{user.id}", icon=":material/mark_email_unread:"):
        with st.spinner("Reading comments on waiting tickets…"):
            st.info(_check_replies(user, rows))
        st.rerun()

    if not rows:
        st.info("No tickets are waiting on a customer. Pick a ticket below to start tracking one.")
    for bucket in ("reply", "reminder_due", "aged", "propose_close", "waiting"):
        items = buckets[bucket]
        if items:
            st.markdown(f"**{_BUCKET_LABEL[bucket]}** · {len(items)}")
            st.dataframe(_table_rows(items), hide_index=True, width="stretch")

    st.divider()
    waiting_keys = {r["ticket_key"]: r for r in rows}
    queue_keys = [i.get("key") for i in issues if i.get("key")]
    options = list(dict.fromkeys([*waiting_keys.keys(), *queue_keys]))
    if not options:
        st.caption("Your queue is empty, so there is no ticket to track.")
        return
    key = st.selectbox(
        "Ticket",
        options,
        key=f"wt_pick_{user.id}",
        format_func=lambda k: f"{k} · waiting" if k in waiting_keys else k,
    )
    _detail(user, key, waiting_keys.get(key))
    from views import project_calendar_ui

    project_calendar_ui.satisfaction_panel(user, list(options))
