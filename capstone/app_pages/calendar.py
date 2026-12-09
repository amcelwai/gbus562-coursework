"""Calendar: month, week and day views, plus manual create, edit, reschedule and cancel.

Manual edits save straight to the live calendar. They don't call Claude and
don't write to runs/log.jsonl.
"""

from __future__ import annotations

import calendar as pycal
from datetime import date, datetime, time, timedelta
from html import escape

import streamlit as st

import approvals
import calendar_store
import tools
import ui

VIEWS = ["Month", "Week", "Day"]
CLIENT_IDS = [c["id"] for c in sorted(tools.CLIENTS, key=lambda c: c["name"])]

st.session_state.setdefault("cal_view", "Week")
st.session_state.setdefault("cal_anchor", date.today())
st.session_state.setdefault("cal_gyms", ui.GYMS)
st.session_state.setdefault("cal_show_cancelled", True)
st.session_state.setdefault("dlg_nonce", 0)

if note := st.session_state.pop("cal_toast", None):
    st.toast(note, icon=":material/check_circle:")


# ------------------------------------------------------------------ dates

def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())        # weeks start on Monday


def visible_days(view: str, anchor: date) -> list[date]:
    if view == "Day":
        return [anchor]
    if view == "Week":
        first = week_start(anchor)
        return [first + timedelta(days=i) for i in range(7)]
    weeks = pycal.Calendar(firstweekday=0).monthdatescalendar(anchor.year, anchor.month)
    return [d for w in weeks for d in w]


def shift(direction: int) -> None:
    view, anchor = st.session_state.cal_view, st.session_state.cal_anchor
    if view == "Day":
        st.session_state.cal_anchor = anchor + timedelta(days=direction)
    elif view == "Week":
        st.session_state.cal_anchor = anchor + timedelta(days=7 * direction)
    else:
        month = anchor.month - 1 + direction
        year = anchor.year + month // 12
        st.session_state.cal_anchor = date(year, month % 12 + 1, 1)


def go_today() -> None:
    st.session_state.cal_anchor = date.today()


def range_label(view: str, anchor: date) -> str:
    if view == "Day":
        return f"{anchor:%A, %B %-d, %Y}"
    if view == "Week":
        first = week_start(anchor)
        last = first + timedelta(days=6)
        if first.month == last.month:
            return f"{first:%B %-d}–{last:%-d, %Y}"
        return f"{first:%b %-d} – {last:%b %-d, %Y}"
    return f"{anchor:%B %Y}"


def open_dialog(session_id: str | None) -> None:
    st.session_state.dlg_nonce += 1
    st.session_state.dlg_open = (session_id, st.session_state.dlg_nonce)


# ------------------------------------------------------------------ dialog

def hours_hint(d: date) -> str:
    hours = tools.GYM_INFO["hours"][f"{d:%A}"]
    if hours is None:
        return f"{d:%A}s are your day off."
    fmt = lambda hhmm: datetime.strptime(hhmm, "%H:%M").strftime("%-I:%M %p")
    return f"{d:%A} hours: {fmt(hours['open'])}–{fmt(hours['close'])}, last start {fmt(hours['last_start'])}."


def close_dialog() -> None:
    st.session_state.pop("dlg_open", None)


@st.dialog("Session", width="medium", on_dismiss=close_dialog)
def session_dialog(session_id: str | None, nonce: int) -> None:
    sessions = {s["id"]: s for s in tools.load_sessions()}
    existing = sessions.get(session_id) if session_id else None
    if session_id and not existing:
        st.error("This session isn't on the calendar any more.", title="Not found")
        return
    cancelled = bool(existing and existing["status"] == "cancelled")
    k = f"{session_id or 'new'}-{nonce}"

    if existing:
        st.caption(f"Session {existing['id']}" + (" · cancelled" if cancelled else ""))
        start0 = tools.parse_time(existing["start"])
    else:
        anchor = st.session_state.cal_anchor
        opening = tools.GYM_INFO["hours"][f"{anchor:%A}"]
        start0 = datetime.combine(anchor, time.fromisoformat(opening["open"]) if opening else time(17, 0))

    client_id = st.selectbox(
        "Client", CLIENT_IDS, key=f"dlg-client-{k}",
        index=CLIENT_IDS.index(existing["client_id"]) if existing else None,
        placeholder="Choose a client", format_func=calendar_store.client_name, disabled=cancelled)
    home = tools.client_by_id(client_id)["home_gym"] if client_id else ui.GYMS[0]
    gym = st.segmented_control(
        "Gym", ui.GYMS, key=f"dlg-gym-{k}", required=True, format_func=ui.gym_label,
        default=existing["gym"] if existing else home, disabled=cancelled)
    with st.container(horizontal=True):
        day = st.date_input("Date", start0.date(), key=f"dlg-date-{k}", format="MM/DD/YYYY",
                            disabled=cancelled)
        at = st.time_input("Start time", start0.time(), step=1800, key=f"dlg-time-{k}", disabled=cancelled)
    focus = st.text_input("Focus", existing.get("focus", "") if existing else "", key=f"dlg-focus-{k}",
                          placeholder="e.g. Upper body push/pull + core", disabled=cancelled)

    if cancelled:
        st.info("This session is cancelled. Restore it to book the same time again.")
        if st.button("Restore session", icon=":material/restore:", type="primary", key=f"dlg-restore-{k}"):
            try:
                calendar_store.restore_session(session_id)
            except ValueError as exc:
                st.error(str(exc), title="Can't restore")
            else:
                finish(f"Restored {calendar_store.client_name(existing['client_id'])}'s session.")
        return

    if not (client_id and gym and day and at):
        st.caption("Choose a client, gym, date and time.")
        return

    start = datetime.combine(day, at)
    st.caption(hours_hint(day))
    check = calendar_store.check_slot(start, gym, ignore_session_id=session_id)
    if check.errors:
        st.error("\n".join(f"- {e}" for e in check.errors), title="This time clashes with another session",
                 icon=":material/event_busy:")
    elif check.warnings:
        st.warning("\n".join(f"- {w}" for w in check.warnings) + "\n\nYou can still save it.",
                   title="Outside your usual hours", icon=":material/schedule:")

    with st.container(horizontal=True):
        label = "Save anyway" if check.warnings else ("Save changes" if existing else "Add session")
        if st.button(label, type="primary", icon=":material/check:", disabled=not check.ok, key=f"dlg-save-{k}"):
            try:
                if existing:
                    calendar_store.update_session(session_id, client_id, gym, start, focus)
                    finish(f"Saved {calendar_store.client_name(client_id)}, {tools.nice_time(start)}.")
                else:
                    calendar_store.create_session(client_id, gym, start, focus)
                    finish(f"Added {calendar_store.client_name(client_id)}, {tools.nice_time(start)}.")
            except ValueError as exc:
                st.error(str(exc), title="Couldn't save")
        if existing:
            confirm_key = f"dlg-confirm-cancel-{k}"
            if not st.session_state.get(confirm_key):
                if st.button("Cancel session", icon=":material/event_busy:", key=f"dlg-cancel-{k}"):
                    st.session_state[confirm_key] = True
                    st.rerun(scope="fragment")
            else:
                if st.button("Yes, cancel it", icon=":material/delete:", key=f"dlg-cancel-yes-{k}"):
                    calendar_store.cancel_session(session_id)
                    finish(f"Cancelled {calendar_store.client_name(existing['client_id'])}'s session.")
                st.button("Keep it", type="tertiary", key=f"dlg-cancel-no-{k}",
                          on_click=lambda: st.session_state.update({confirm_key: False}))


def finish(message: str) -> None:
    close_dialog()
    st.session_state.cal_toast = message
    ui.mark_seen()
    st.rerun()


@st.dialog("Reset test data")
def reset_dialog() -> None:
    st.write("This puts the calendar back to calendar_original.json and clears approval statuses "
             "and the Sent folder. The run logs are not touched.")
    with st.container(horizontal=True):
        if st.button("Reset", type="primary", icon=":material/restart_alt:", key="reset-yes"):
            approvals.reset_test_data()
            st.session_state.cal_toast = "Test data reset."
            ui.mark_seen()
            st.rerun()
        if st.button("Keep my changes", type="tertiary", key="reset-no"):
            st.rerun()


# ------------------------------------------------------------------ session cards

def session_card(s: dict) -> None:
    cancelled = s["status"] == "cancelled"
    key = f"sess-{s['gym']}-{s['id']}" + ("-cancelled" if cancelled else "")
    with st.container(border=True, key=key):
        when = ui.time_range(s["start"])
        st.markdown(f"~~{when}~~" if cancelled else f"**{when}**")
        st.markdown(escape(calendar_store.client_name(s["client_id"])))
        st.caption(f"{ui.gym_label(s['gym'])} · {s.get('focus') or 'No focus yet'}")
        updated = s.get("updated") or {}
        with st.container(horizontal=True, gap="small", vertical_alignment="center"):
            if cancelled:
                st.badge("Cancelled", color="red")
            elif updated.get("by") == "approval":
                st.badge("Approved", icon=":material/check:", color="green")
            elif updated.get("by") == "manual":
                st.badge("Edited", color="gray")
            st.button("Edit", icon=":material/edit:", type="tertiary", key=f"edit-{s['id']}",
                      on_click=open_dialog, args=(s["id"],), help="Edit, reschedule or cancel")


def day_heading(d: date) -> str:
    label = f"**{d:%a}** {d:%b %-d}"
    return f":green[{label}]" if d == date.today() else label


# ------------------------------------------------------------------ page

with st.container(horizontal=True, vertical_alignment="bottom"):
    st.segmented_control("View", VIEWS, key="cal_view", required=True, persist_state="session",
                         label_visibility="collapsed")
    st.button("", icon=":material/chevron_left:", key="cal-prev", on_click=shift, args=(-1,), help="Previous")
    st.button("Today", key="cal-today", on_click=go_today)
    st.button("", icon=":material/chevron_right:", key="cal-next", on_click=shift, args=(1,), help="Next")
    st.date_input("Go to date", key="cal_anchor", format="MM/DD/YYYY", persist_state="session",
                  label_visibility="collapsed", width=150)
    st.space("stretch")
    st.button("New session", icon=":material/add:", type="primary", key="cal-new",
              on_click=open_dialog, args=(None,))
    action = st.menu_button("", options=["Reset test data"], icon=":material/more_vert:", key="cal-more",
                            help="More")

view, anchor = st.session_state.cal_view, st.session_state.cal_anchor
st.subheader(range_label(view, anchor))

with st.container(horizontal=True, vertical_alignment="center"):
    gyms = st.pills("Gyms", ui.GYMS, selection_mode="multi", key="cal_gyms", persist_state="session",
                    format_func=ui.gym_label, label_visibility="collapsed")
    show_cancelled = st.toggle("Show cancelled", key="cal_show_cancelled", persist_state="session")
    st.html(ui.legend_html(), width="content")

days = visible_days(view, anchor)
all_sessions = tools.load_sessions()
shown = sorted(
    (s for s in all_sessions
     if days[0] <= tools.parse_time(s["start"]).date() <= days[-1]
     and s["gym"] in (gyms or [])
     and (show_cancelled or s["status"] != "cancelled")),
    key=lambda s: s["start"])
by_day: dict[date, list[dict]] = {}
for s in shown:
    by_day.setdefault(tools.parse_time(s["start"]).date(), []).append(s)

in_range = [s for s in shown if view != "Month" or tools.parse_time(s["start"]).month == anchor.month]
booked = [s for s in in_range if s["status"] != "cancelled"]
st.caption(f"{len(booked)} booked session{'s' * (len(booked) != 1)} · "
           f"${len(booked) * tools.SESSION_PRICE:,} · {len(in_range) - len(booked)} cancelled")

if not gyms:
    st.info("Pick at least one gym to see sessions.", icon=":material/filter_alt:")

elif view == "Week":
    for d, col in zip(days, st.columns(7, gap="small")):
        with col:
            st.markdown(day_heading(d))
            todays = by_day.get(d, [])
            if tools.GYM_INFO["hours"][f"{d:%A}"] is None and not todays:
                st.caption("Day off")
            elif not todays:
                st.caption("No sessions")
            for s in todays:
                session_card(s)

elif view == "Day":
    st.caption(hours_hint(anchor))
    todays = by_day.get(anchor, [])
    if not todays:
        st.info("No sessions on this day.", icon=":material/event_available:")
    for s in todays:
        session_card(s)

else:  # Month
    cells = []
    for d in days:
        chips = []
        for s in by_day.get(d, []):
            cancelled = s["status"] == "cancelled"
            color = ui.RED if cancelled else ui.GYM_COLORS[s["gym"]]
            name = calendar_store.client_name(s["client_id"])
            tip = (f"{ui.time_range(s['start'])} · {name} · {ui.gym_label(s['gym'])}"
                   f" · {s.get('focus') or 'No focus yet'}" + (" (cancelled)" if cancelled else ""))
            short = tools.parse_time(s["start"]).strftime("%-I:%M%p").lower().replace(":00", "")
            chips.append(
                f'<div class="chip{" cx" if cancelled else ""}" title="{escape(tip)}" '
                f'style="--c:{color}"><span class="dot"></span>'
                f'<span class="txt">{short} {escape(name.split()[0])} · {escape(ui.gym_label(s["gym"]))}</span></div>')
        classes = "cell" + (" out" if d.month != anchor.month else "") + (" today" if d == date.today() else "")
        off = tools.GYM_INFO["hours"][f"{d:%A}"] is None
        cells.append(f'<div class="{classes}"><div class="num">{d.day}</div>'
                     + ("".join(chips) or ('<div class="off">Day off</div>' if off else "")) + "</div>")
    heads = "".join(f'<div class="head">{n}</div>' for n in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    st.html(f"""<style>
.month {{ display:grid; grid-template-columns:repeat(7, minmax(0, 1fr)); gap:0.25rem; font-size:0.75rem; }}
.month .head {{ font-weight:600; color:#4B5563; padding:0.25rem; }}
.month .cell {{ background:#fff; border:1px solid #E5E7EB; border-radius:0.5rem; min-height:6rem;
  padding:0.25rem; display:flex; flex-direction:column; gap:0.125rem; overflow:hidden; }}
.month .cell.out {{ background:#F9FAFB; opacity:0.6; }}
.month .num {{ font-weight:600; color:#111827; width:1.5rem; height:1.5rem; display:flex;
  align-items:center; justify-content:center; border-radius:999px; }}
.month .today .num {{ background:#16A34A; color:#fff; }}
.month .chip {{ display:flex; align-items:center; gap:0.25rem; border-radius:0.25rem;
  padding:0.0625rem 0.25rem; background:color-mix(in srgb, var(--c) 10%, white); white-space:nowrap; }}
.month .chip .dot {{ width:0.5rem; height:0.5rem; border-radius:999px; background:var(--c); flex:none; }}
.month .chip .txt {{ overflow:hidden; text-overflow:ellipsis; color:#111827; }}
.month .chip.cx .txt {{ text-decoration:line-through; color:#6B7280; }}
.month .off {{ color:#9CA3AF; }}
@media (max-width: 640px) {{
  .month .cell {{ min-height:3.5rem; flex-direction:row; flex-wrap:wrap; align-content:flex-start; }}
  .month .num {{ width:100%; justify-content:flex-start; }}
  .month .today .num {{ width:1.5rem; justify-content:center; }}
  .month .chip {{ background:none; padding:0; }}
  .month .chip .txt, .month .off {{ display:none; }}
}}
</style><div class="month">{heads}{''.join(cells)}</div>""")
    st.caption("Hover a session for its time, client, gym and focus. Pick a date and switch to Day to edit it.")

# Dialogs open last so the page behind them is already drawn.
if action == "Reset test data":
    reset_dialog()
if "dlg_open" in st.session_state:
    session_id, nonce = st.session_state.dlg_open
    session_dialog(session_id, nonce)
