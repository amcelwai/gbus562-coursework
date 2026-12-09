"""Dashboard: today's sessions, pending approvals and this week's AI spend."""

from __future__ import annotations

from datetime import date, datetime

import streamlit as st

import activity
import approvals
import email_service
import settings
import tools
import ui

today = date.today()
sessions = tools.load_sessions()
todays = sorted((s for s in sessions if tools.parse_time(s["start"]).date() == today and s["status"] != "cancelled"),
                key=lambda s: s["start"])
upcoming = sorted((s for s in sessions if tools.parse_time(s["start"]) > datetime.now() and s["status"] != "cancelled"),
                  key=lambda s: s["start"])

emails = {e.id: e for e in email_service.list_inbox()}
records = approvals.load()
pending = [eid for eid in emails if approvals.status_of(records.get(eid)) == "pending"]
new = [eid for eid in emails if approvals.status_of(records.get(eid)) == "new"]

prefs = settings.load()
calls, _ = activity.load_calls()
week = activity.totals(activity.in_period(calls, "week"), prefs)

st.caption(f"{today:%A, %B %-d, %Y}")

# ------------------------------------------------------------------ summary cards

with st.container(horizontal=True):
    with st.container(border=True, key="stat-today"):
        st.metric("Sessions today", len(todays))
        if todays:
            first = tools.parse_time(todays[0]["start"])
            st.caption(f"First at {first:%-I:%M %p} · ${len(todays) * tools.SESSION_PRICE:,}")
        else:
            st.caption("Nothing booked today")
    with st.container(border=True, key="stat-pending"):
        st.metric("Pending approvals", len(pending))
        st.caption(f"{len(new)} new email{'s' * (len(new) != 1)} not drafted yet")
    with st.container(border=True, key="stat-spend"):
        st.metric("AI spend this week", ui.money(week.cost) + ("+" if week.uncosted else ""))
        st.caption(f"{week.drafts} draft{'s' * (week.drafts != 1)} · {week.calls} call{'s' * (week.calls != 1)} · "
                   f"{week.tokens:,} tokens")

# ------------------------------------------------------------------ today + approvals

left, right = st.columns(2, gap="medium")

with left:
    st.subheader("Today's sessions", anchor=False)
    if todays:
        for s in todays:
            ui.session_card(s)
    else:
        st.info("No sessions today." + (" Monday is your day off." if today.weekday() == 0 else ""),
                icon=":material/event_available:")
        if upcoming:
            st.caption("Next up")
            ui.session_card(upcoming[0], show_date=True)
    if st.button("Open calendar", icon=":material/calendar_month:", key="dash-cal"):
        st.session_state.cal_anchor = today
        st.switch_page("app_pages/calendar.py")


def open_email(email_id: str) -> None:
    st.session_state.appr_selected = email_id
    st.session_state.appr_folder = "Inbox"
    st.session_state.appr_filter = "Pending"


with right:
    st.subheader("Pending approvals", anchor=False)
    if not pending:
        st.info("No pending approvals.", icon=":material/task_alt:")
    for eid in pending[:5]:
        e = emails[eid]
        rec = records[eid]
        changes = rec.get("changes", [])
        with st.container(border=True, key=f"mail-dash-{eid.removesuffix('.txt')}"):
            st.markdown(f"**{ui.md_escape(e.from_name)}** · {ui.md_escape(e.subject)}")
            if rec.get("blocked"):
                st.caption(":red[Guardrail blocked: needs you]")
            elif changes:
                st.caption(" · ".join(f"{c['action'].title()} {tools.nice_time(tools.parse_time(c['start']))}"
                                      for c in changes))
            else:
                st.caption("Reply only, no calendar change")
            if st.button("Review", icon=":material/chevron_right:", type="tertiary", key=f"dash-open-{eid}",
                         on_click=open_email, args=(eid,)):
                st.switch_page("app_pages/approvals.py")
    if len(pending) > 5:
        st.caption(f"And {len(pending) - 5} more.")
    if new:
        st.caption(f"{len(new)} new email{'s' * (len(new) != 1)} waiting to be drafted.")
    if st.button("Open approvals", icon=":material/inbox:", key="dash-appr"):
        st.switch_page("app_pages/approvals.py")

    st.subheader("AI spend", anchor=False)
    with st.container(border=True, key="stat-spend-detail"):
        month = activity.totals(activity.in_period(calls, "month"), prefs)
        every = activity.totals(calls, prefs)
        st.markdown(f"This week **{ui.money(week.cost)}** · This month **{ui.money(month.cost)}**")
        if every.drafts and not every.uncosted:
            st.caption(f"Average {ui.money(every.cost / every.drafts)} per drafted email "
                       f"across {every.drafts} drafts.")
        if every.uncosted:
            st.caption(f":orange[{every.uncosted} call{'s' * (every.uncosted != 1)} have no price yet. "
                       "Add the model's prices in Settings.]")
        if st.button("Open AI Activity", icon=":material/monitoring:", type="tertiary", key="dash-ai"):
            st.switch_page("app_pages/activity.py")
