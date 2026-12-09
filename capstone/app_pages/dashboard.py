"""Dashboard: what's happening, what needs you, and how the business and the AI are doing.

All numbers come from dashboard_data.py, which reads the app's own files.
"""

from __future__ import annotations

from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st

import activity
import approvals
import dashboard_data as dd
import email_service
import settings
import tools
import ui

# A button callback below picked a page to open: go there before drawing anything.
if target := st.session_state.pop("dash_goto", None):
    st.switch_page(target)

st.session_state.setdefault("dash_period", "This week")

now = datetime.now()
today = now.date()

sessions = tools.load_sessions()
records = approvals.load()
emails = email_service.list_inbox()
prefs = settings.load()
calls, _ = activity.load_calls()

statuses = {e.id: approvals.status_of(records.get(e.id)) for e in emails}
pending_ids = [eid for eid, s in statuses.items() if s == "pending"]
new_ids = [eid for eid, s in statuses.items() if s == "new"]
todays = [s for s in dd.booked(sessions) if dd.day_of(s) == today]
upcoming = sorted((s for s in dd.booked(sessions) if tools.parse_time(s["start"]) >= now), key=lambda s: s["start"])


def bars(df: pd.DataFrame, cat: str, val: str, color: str | None, domain: list[str], colors: list[str],
         horizontal: bool = False, legend: bool = False, height: int = 220, money: bool = False) -> alt.Chart:
    """A plain bar chart: fixed colors, no zoom, labels kept level."""
    cat_axis = alt.Axis(title=None, labelAngle=0, labelOverlap="greedy", labelLimit=140)
    val_axis = (alt.Axis(title=None, format="$.2f", grid=True) if money
                else alt.Axis(title=None, format="d", tickMinStep=1, grid=True))
    c = alt.X(f"{cat}:N", sort=domain, axis=cat_axis) if not horizontal else alt.Y(f"{cat}:N", sort=domain,
                                                                                   axis=cat_axis)
    v = alt.Y(f"{val}:Q", axis=val_axis, stack=True) if not horizontal else alt.X(f"{val}:Q", axis=val_axis)
    enc = {"x": c, "y": v} if not horizontal else {"y": c, "x": v}
    if color:
        enc["color"] = alt.Color(f"{color}:N", scale=alt.Scale(domain=domain if color == cat else
                                                               list(dict.fromkeys(df[color])), range=colors),
                                 legend=alt.Legend(orient="bottom", title=None) if legend else None)
    else:
        enc["color"] = alt.value(colors[0])
    tooltip = [f"{cat}:N"] + ([f"{color}:N"] if color and color != cat else []) + \
              [alt.Tooltip(f"{val}:Q", format="$.4f" if money else "d")]
    return alt.Chart(df).mark_bar(cornerRadiusEnd=3).encode(**enc, tooltip=tooltip).properties(height=height)


def plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word if n == 1 else (many or word + 's')}"


# ------------------------------------------------------------------ navigation helpers

def go_approvals(email_id: str | None = None, filter_: str = "All") -> None:
    st.session_state.appr_folder = "Inbox"
    st.session_state.appr_filter = filter_
    if email_id:
        st.session_state.appr_selected = email_id
    st.session_state.dash_goto = "app_pages/approvals.py"


def go_session(session: dict | None = None, day=None, edit: bool = False) -> None:
    st.session_state.cal_anchor = dd.day_of(session) if session else (day or today)
    st.session_state.cal_view = "Day" if session else "Week"
    if session and edit:
        st.session_state.dlg_nonce = st.session_state.get("dlg_nonce", 0) + 1
        st.session_state.dlg_open = (session["id"], st.session_state.dlg_nonce)
    st.session_state.dash_goto = "app_pages/calendar.py"


def go_page(path: str) -> None:
    st.session_state.dash_goto = path


# ------------------------------------------------------------------ header

hour = now.hour
greeting = "Good morning" if hour < 12 else "Good afternoon" if hour < 17 else "Good evening"
status = [plural(len(todays), "session") + " today"]
if pending_ids:
    status.append(plural(len(pending_ids), "draft") + " waiting for you")
if upcoming:
    nxt = upcoming[0]
    status.append(f"next: {tools.parse_time(nxt['start']):%a %-I:%M %p} at {dd.gym_name(nxt['gym'])}")

with st.container(horizontal=True, vertical_alignment="center", key="dash-header"):
    with st.container(gap="xxsmall", width="stretch"):
        st.markdown(f"**{greeting}.** {' · '.join(status)}")
        st.caption(f"{today:%A, %B %-d, %Y}")
    if pending_ids:
        st.button(f"Review {plural(len(pending_ids), 'draft')}", type="primary", icon=":material/inbox:",
                  key="dash-main", on_click=go_approvals, kwargs={"filter_": "Pending"})
    elif new_ids:
        st.button(f"Draft {plural(len(new_ids), 'new email')}", type="primary", icon=":material/auto_awesome:",
                  key="dash-main", on_click=go_approvals, kwargs={"filter_": "New"})
    else:
        st.button("Open calendar", type="primary", icon=":material/calendar_month:", key="dash-main",
                  on_click=go_session)

st.segmented_control("Period", list(dd.PERIODS), key="dash_period", required=True, persist_state="session",
                     label_visibility="collapsed")
cur, prev = dd.period(dd.PERIODS[st.session_state.dash_period], today)

# ------------------------------------------------------------------ key numbers

biz, biz_prev = dd.business(sessions, records, cur), dd.business(sessions, records, prev)
ai, ai_prev = dd.ai_stats(calls, prefs, cur), dd.ai_stats(calls, prefs, prev)
spend = dd.daily_spend(calls, prefs, today)
old_drafts = [eid for eid in pending_ids
              if (d := records[eid].get("drafted_at")) and (now - datetime.fromisoformat(d)).total_seconds() > 86400]


def vs(diff: float, text: str) -> str:
    if not diff:
        return "No change"
    return f"{'+' if diff > 0 else '-'}{text}"


def tone(diff: float) -> dict:
    """Green when a number went up, gray when it went down or stayed the same.
    (Red is kept for cancellations and errors.)"""
    return {"delta_color": "normal" if diff > 0 else "off", "delta_arrow": "auto" if diff else "off"}


with st.container(horizontal=True, key="dash-kpis"):
    with st.container(border=True, key="stat-sessions", height="stretch"):
        diff = biz.sessions - biz_prev.sessions
        st.metric("Sessions", biz.sessions, vs(diff, str(abs(diff))), **tone(diff),
                  help=f"Booked sessions {cur.label}, compared with {prev.label} ({biz_prev.sessions}).")
    with st.container(border=True, key="stat-revenue", height="stretch"):
        diff = biz.revenue - biz_prev.revenue
        st.metric("Revenue", f"${biz.revenue:,.0f}", vs(diff, f"${abs(diff):,.0f}"), **tone(diff),
                  help=f"Booked sessions × ${tools.SESSION_PRICE} plus late fees charged "
                       f"(${biz.fees:,.0f} {cur.label}). {prev.label.capitalize()}: ${biz_prev.revenue:,.0f}.")
    with st.container(border=True, key="stat-hours", height="stretch"):
        diff = round((biz.utilization - biz_prev.utilization) * 100)
        st.metric("Hours booked", f"{biz.utilization:.0%}", vs(diff, f"{abs(diff)} pt{"s" if abs(diff) != 1 else ""}"), **tone(diff),
                  help=f"{biz.booked_hours:.0f} of {biz.open_hours:.0f} working hours {cur.label} are booked "
                       "(working hours come from the gym schedule; Monday off).")
    with st.container(border=True, key="stat-pending", height="stretch"):
        st.metric("Drafts waiting", len(pending_ids),
                  f"{len(old_drafts)} over 24h old" if old_drafts else "None over 24h",
                  delta_color="orange" if old_drafts else "off", delta_arrow="off",
                  help="Drafts waiting for Approve, Edit or Reject.")
    with st.container(border=True, key="stat-spend", height="stretch"):
        diff = round(ai.cost - ai_prev.cost, 4)
        st.metric("AI spend", ui.money(ai.cost) + ("+" if ai.uncosted else ""), vs(diff, ui.money(abs(diff))),
                  delta_color="off", delta_arrow="auto" if diff else "off",
                  help=f"Claude API cost {cur.label} (tokens × the prices in Settings). "
                       f"{prev.label.capitalize()}: {ui.money(ai_prev.cost)}.")
st.caption(f"Changes are compared with {prev.label}.")

# ------------------------------------------------------------------ needs attention + today

ICONS = {"error": ":material/error:", "warning": ":material/warning:", "info": ":material/info:",
         "customer": ":material/person_add:", "reply": ":material/mark_email_unread:",
         "unknown": ":material/gpp_maybe:"}
SHOWN = 8           # items listed in Needs attention
COLORS = {"error": "red", "suspect": "orange", "person": "blue", "warning": "orange", "info": "gray"}


def mark_handled(email_id: str, name: str) -> None:
    approvals.mark_handled(email_id)
    ui.mark_seen()
    st.toast(f"Marked the email from {name} as handled.", icon=":material/task_alt:")

left, right = st.columns([3, 2], gap="medium")

with left:
    st.subheader("Needs attention", anchor=False)
    items = dd.attention(sessions, records, emails, now)
    with st.container(border=True, key="panel-attention"):
        if not items:
            st.success("All caught up. Nothing needs you right now.", icon=":material/task_alt:")
        def short(text: str, n: int = 120) -> str:
            text = " ".join(text.split())
            return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "…"

        for i, a in enumerate(items[:SHOWN]):
            with st.container(horizontal=True, vertical_alignment="top", wrap=False, key=f"att-{i}"):
                st.markdown(f":{COLORS[a.severity]}[{ICONS.get(a.kind, ICONS.get(a.severity))}]", width="content")
                with st.container(gap="xxsmall", width="stretch"):
                    st.markdown(f"**{ui.md_escape(a.title)}**")
                    st.caption(ui.md_escape(short(a.detail)), help=a.detail if len(a.detail) > 120 else None)
                    with st.container(horizontal=True, gap="small"):
                        if a.kind == "new":
                            st.button("Draft", key=f"att-go-{i}", type="tertiary", icon=":material/chevron_right:",
                                      on_click=go_approvals, kwargs={"filter_": "New"})
                        elif a.kind in ("customer", "reply", "unknown"):
                            st.button("Open", key=f"att-go-{i}", type="tertiary", icon=":material/chevron_right:",
                                      on_click=go_approvals, kwargs={"email_id": a.email_id})
                            st.button("Handled", key=f"att-done-{i}", type="tertiary", icon=":material/check:",
                                      on_click=mark_handled,
                                      args=(a.email_id, approvals.display_name(email_service.get_email(a.email_id))),
                                      help="You've replied or dealt with it yourself. Clears it from this list.")
                        elif a.email_id:
                            st.button("Redraft" if a.kind == "clash" else "Open", key=f"att-go-{i}",
                                      type="tertiary", icon=":material/chevron_right:",
                                      on_click=go_approvals, kwargs={"email_id": a.email_id})
                        elif a.session:
                            st.button("Fix", key=f"att-go-{i}", type="tertiary", icon=":material/chevron_right:",
                                      on_click=go_session, kwargs={"session": a.session, "edit": True})
        if len(items) > SHOWN:
            st.caption(f"And {len(items) - SHOWN} more. Clear some to see the rest.")

with right:
    st.subheader(f"Today · {today:%a %b %-d}", anchor=False)
    line = dd.timeline(sessions, today)
    if not line:
        st.info("No sessions today." + (" Monday is your day off." if today.weekday() == 0 else ""),
                icon=":material/event_available:")
        if upcoming:
            st.caption("Next up")
            ui.session_card(upcoming[0], show_date=True)
    now_shown = False
    for item in line:
        s = item["session"]
        if not now_shown and tools.parse_time(s["start"]) > now:
            st.badge(f"Now · {now:%-I:%M %p}", color="green", icon=":material/schedule:")
            now_shown = True
        ui.session_card(s)
        if gap := item["gap"]:
            free = gap["free"] - gap["travel"]
            parts = []
            if gap["travel"]:
                parts.append(f":material/directions_car: {gap['travel']} min travel to {dd.gym_name(gap['to'])}")
            if free > 0:
                h, m = divmod(free, 60)
                parts.append(" ".join(x for x in (f"{h}h" if h else "", f"{m}m" if m else "") if x) + " free")
            st.caption(" · ".join(parts) or "Back to back")
    if line and not now_shown:
        st.badge("Done for today", color="gray", icon=":material/check:")

# ------------------------------------------------------------------ at a glance + recent activity

gym_ids = list(tools.GYM_INFO["gyms"])
gym_names = [dd.gym_name(g) for g in gym_ids]
gym_colors = [ui.GYM_COLORS[g] for g in gym_ids]

left, right = st.columns([3, 2], gap="medium")

with left:
    st.subheader(f"Sessions {cur.label}", anchor=False)
    with st.container(border=True, key="panel-week-chart"):
        if not biz.sessions:
            st.info(f"No sessions booked {cur.label}.", icon=":material/event_busy:")
        else:
            rows = dd.sessions_by_day(sessions, cur)
            days = [r["Day"] for r in rows]
            long = pd.DataFrame([{"Day": r["Day"], "Gym": dd.gym_name(g), "Sessions": r[g]}
                                 for r in rows for g in gym_ids])
            chart = bars(long, "Day", "Sessions", "Gym", days, gym_colors, legend=True, height=240)
            chart = chart.encode(color=alt.Color("Gym:N", scale=alt.Scale(domain=gym_names, range=gym_colors),
                                                 legend=alt.Legend(orient="bottom", title=None)))
            st.altair_chart(chart, alt=f"Sessions per day {cur.label}, stacked by gym")
            st.caption(f"{plural(biz.sessions, 'session')} · {biz.booked_hours:.0f} hours · Mondays are days off.")
    st.button("Open calendar", icon=":material/calendar_month:", key="dash-cal", on_click=go_session,
              kwargs={"day": today if cur.has(today) else cur.start})

with right:
    st.subheader("Recent activity", anchor=False)
    events = dd.recent_activity(sessions, records, emails)
    with st.container(border=True, key="panel-activity"):
        if not events:
            st.caption("Nothing yet. Drafts, sent replies and calendar edits will show here.")
        for i, e in enumerate(events):
            with st.container(horizontal=True, vertical_alignment="top", wrap=False, key=f"act-{i}"):
                st.markdown(e["icon"], width="content")
                with st.container(gap="xxsmall", width="stretch"):
                    st.markdown(ui.md_escape(e["text"]))
                    if e["detail"]:
                        st.caption(ui.md_escape(e["detail"][:90]))
                st.caption(dd.ago(e["when"], now), width="content")

# ------------------------------------------------------------------ business snapshot

st.subheader("Business", anchor=False)
c1, c2, c3 = st.columns(3, gap="medium")

with c1, st.container(border=True, key="panel-gym-mix", height="stretch"):
    st.markdown(f"**Gym mix** · {cur.label}")
    mix = dd.gym_mix(sessions, cur)
    if not sum(mix.values()):
        st.caption(f"No sessions {cur.label}.")
    else:
        df = pd.DataFrame([{"Gym": dd.gym_name(g), "Sessions": mix[g]} for g in gym_ids])
        st.altair_chart(bars(df, "Gym", "Sessions", "Gym", gym_names, gym_colors, horizontal=True, height=130),
                        alt=f"Sessions per gym {cur.label}")
        total = sum(mix.values())
        st.caption(" · ".join(f"{dd.gym_name(g)} {mix[g] / total:.0%}" for g in gym_ids))

with c2, st.container(border=True, key="panel-top-clients", height="stretch"):
    st.markdown(f"**Top clients** · {cur.label}")
    top = dd.top_clients(sessions, cur)
    if not top:
        st.caption(f"No sessions {cur.label}.")
    else:
        st.dataframe(pd.DataFrame(top, columns=["Client", "Sessions"]), hide_index=True,
                     column_config={"Sessions": st.column_config.ProgressColumn(
                         format="%d", min_value=0, max_value=max(n for _, n in top))},
                     alt=f"Clients with the most sessions {cur.label}")

with c3, st.container(border=True, key="panel-checkins", height="stretch"):
    st.markdown("**Check in with**")
    st.caption(f"No session in {dd.CHECK_IN_DAYS}+ days and nothing booked.")
    quiet = dd.check_ins(sessions, today)
    if not quiet:
        st.caption(":green[:material/check: Every client has a recent or upcoming session.]")
    for r in quiet[:5]:
        when = f"last session {r['days']} days ago" if r["days"] is not None else "no sessions yet"
        st.markdown(f"**{ui.md_escape(r['name'])}**")
        st.caption(when.capitalize())
    if len(quiet) > 5:
        st.caption(f"And {len(quiet) - 5} more.")

fees = dd.late_fees(records, cur)
parts = [f":red[{plural(biz.cancelled, 'cancelled session')}]" if biz.cancelled else "No cancellations"]
parts.append(f"${biz.fees:,.0f} in late fees ({plural(len(fees), 'charge')})" if fees else "no late fees")
st.caption(f"{' · '.join(parts)} {cur.label}.")

# ------------------------------------------------------------------ AI assistant

st.subheader("AI assistant", anchor=False)
outcomes = dd.draft_outcomes(records, cur)
decided = outcomes["approved"] + outcomes["edited_sent"] + outcomes["rejected"]

left, right = st.columns([2, 3], gap="medium")
with left:
    with st.container(horizontal=True, key="dash-ai-stats"):
        with st.container(border=True, key="stat-ai-asis"):
            st.metric("Approved as-is", f"{outcomes['approved'] / decided:.0%}" if decided else "–",
                      help="Of the drafts you approved, edited or rejected, the share sent without changes.")
        with st.container(border=True, key="stat-ai-cost"):
            st.metric("Cost per draft", f"${ai.avg_cost:.2f}" if ai.avg_cost is not None else "–",
                      help=f"Exact: {ui.money(ai.avg_cost)} per drafted email {cur.label}.")
        with st.container(border=True, key="stat-ai-time"):
            st.metric("Draft time", f"{ai.avg_seconds:.1f}s" if ai.avg_seconds is not None else "–",
                      help="Average total Claude time per drafted email.")
        with st.container(border=True, key="stat-ai-errors"):
            st.metric("Error rate", f"{ai.error_rate:.1%}" if ai.calls else "–",
                      help=f"{plural(ai.errors, 'failed call')} out of {ai.calls} {cur.label}.")
    st.caption(f"{plural(ai.drafts, 'draft')} and {plural(ai.calls, 'Claude call')} {cur.label}.")

with right, st.container(border=True, key="panel-outcomes"):
    st.markdown(f"**Draft outcomes** · emails drafted {cur.label}")
    if not sum(outcomes.values()):
        st.caption(f"No drafts {cur.label}. Reset test data clears these.")
    else:
        labels = list(dd.OUTCOMES.values())
        palette = {"approved": "#16A34A", "edited_sent": "#64748B", "rejected": "#DC2626",
                   "not_booking": "#94A3B8", "pending": "#CA8A04"}
        df = pd.DataFrame([{"Outcome": dd.OUTCOMES[k], "Emails": v} for k, v in outcomes.items()])
        st.altair_chart(bars(df, "Outcome", "Emails", "Outcome", labels, [palette[k] for k in dd.OUTCOMES],
                             horizontal=True, height=190),
                        alt=f"What happened to the drafts made {cur.label}")

with st.container(border=True, key="panel-spend"):
    st.markdown("**Daily AI spend** · last 14 days")
    df = pd.DataFrame(spend).rename(columns={"Spend ($)": "Spend"})
    st.altair_chart(bars(df, "Day", "Spend", None, list(df["Day"]), ["#64748B"], height=200, money=True),
                    alt="Claude API spend per day for the last 14 days")
st.button("Open AI Activity", icon=":material/monitoring:", key="dash-ai", on_click=go_page,
          args=("app_pages/activity.py",))
