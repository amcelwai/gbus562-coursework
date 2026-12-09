"""AI Activity: every Claude API call, with tokens, latency, cost and the full request and response."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

import activity
import settings
import ui
from agent import LOG_FILE

prefs = settings.load()
calls, unreadable = activity.load_calls()

if unreadable:
    st.warning(f"{unreadable} line{'s' * (unreadable != 1)} in runs/calls.jsonl couldn't be read and "
               f"{'are' if unreadable != 1 else 'is'} skipped.", icon=":material/warning:")

missing = sorted({c["model"] for c in calls if activity.call_cost(c, prefs) is None})
if missing:
    with st.container(border=True):
        st.warning(f"No prices entered for {', '.join(missing)}. Their cost shows as unknown until you "
                   "add prices in Settings.", title="Prices needed", icon=":material/payments:")
        st.page_link("app_pages/settings.py", label="Open Settings", icon=":material/settings:")

# ------------------------------------------------------------------ totals

with st.container(horizontal=True):
    for label, period in [("Today", "today"), ("This week", "week"), ("This month", "month")]:
        t = activity.totals(activity.in_period(calls, period), prefs)
        with st.container(border=True, key=f"stat-{period}"):
            st.metric(label, ui.money(t.cost) + ("+" if t.uncosted else ""))
            st.caption(f"{t.calls} call{'s' * (t.calls != 1)} · {t.drafts} draft{'s' * (t.drafts != 1)}  \n"
                       f"{t.tokens:,} tokens ({t.input_tokens:,} in / {t.output_tokens:,} out)")
    every = activity.totals(calls, prefs)
    with st.container(border=True, key="stat-avg"):
        costed_drafts = every.drafts if not every.uncosted else None
        st.metric("Average per drafted email",
                  ui.money(every.cost / every.drafts) if every.drafts and costed_drafts else "–")
        st.caption(f"Across {every.drafts} draft{'s' * (every.drafts != 1)} and {every.calls} calls  \n"
                   + (f"{every.calls / every.drafts:.1f} calls per draft" if every.drafts else "No drafts yet"))

st.caption("Cost = tokens reported in each API response × the prices in Settings. "
           "A + means some calls have no price yet. Drafts made before call recording started are only "
           "in runs/log.jsonl.")

# ------------------------------------------------------------------ table

if not calls:
    st.info("No Claude calls recorded yet. Draft an email in Approvals and each call shows up here.",
            icon=":material/smart_toy:")
    st.stop()

period = st.segmented_control("Show", ["All", "Today", "This week", "This month"], key="act_period",
                              default="All", required=True, persist_state="session",
                              label_visibility="collapsed")
shown = calls if period == "All" else activity.in_period(
    calls, {"Today": "today", "This week": "week", "This month": "month"}[period])
shown = sorted(shown, key=lambda c: c["timestamp"], reverse=True)

table = pd.DataFrame([{
    "Time": c["local_time"],
    "Trigger": c.get("trigger", ""),
    "Model": c["model"],
    "Turn": c.get("turn"),
    "Input tokens": c.get("input_tokens", 0),
    "Output tokens": c.get("output_tokens", 0),
    "Latency (s)": c.get("latency_seconds"),
    "Cost": activity.call_cost(c, prefs),
    "Status": "Error" if c.get("error") else "OK",
    "Request id": c["request_id"],
    "Log line": c.get("log_line"),
} for c in shown])

event = st.dataframe(
    table, key="calls_table", on_select="rerun", selection_mode="single-row", hide_index=True,
    alt="Claude API calls with tokens, latency and cost",
    column_config={
        "Time": st.column_config.DatetimeColumn(format="MMM D, h:mm:ss a"),
        "Cost": st.column_config.NumberColumn(format="$%.4f"),
        "Latency (s)": st.column_config.NumberColumn(format="%.2f"),
        "Input tokens": st.column_config.NumberColumn(format="localized"),
        "Output tokens": st.column_config.NumberColumn(format="localized"),
    })

# ------------------------------------------------------------------ detail

def call_label(i: int) -> str:
    c = shown[i]
    return f"{c['local_time']:%b %-d, %-I:%M:%S %p} · {c.get('trigger', '')} · turn {c.get('turn')}"


rows = event.selection.rows if event and event.selection else []
picked = st.selectbox("Open a call", range(len(shown)), index=None, format_func=call_label, key="act_call",
                      placeholder="Click a row above, or pick a call here",
                      help="Shows the full request sent to Claude and the full response.")
if rows:
    picked = rows[0]
if picked is None:
    st.stop()
call = shown[picked]

with st.container(border=True, key="call-detail"):
    with st.container(horizontal=True, vertical_alignment="center"):
        st.subheader(f"{call.get('trigger', '')} · turn {call.get('turn')}", anchor=False)
        st.space("stretch")
        if call.get("error"):
            st.badge("Error", color="red", icon=":material/error:")
        else:
            st.badge(call.get("stop_reason") or "ok", color="gray")
    cost = activity.call_cost(call, prefs)
    prices = call.get("prices_per_mtok") or settings.prices_for(call["model"], prefs)
    st.markdown(
        f"Time: **{call['local_time']:%b %-d, %Y %-I:%M:%S %p}** · Model: **{call['model']}** · "
        f"Latency: **{call.get('latency_seconds', 0):.2f}s**  \n"
        f"Tokens: **{call.get('input_tokens', 0):,} in / {call.get('output_tokens', 0):,} out** · "
        f"Cost: **{ui.money(cost) if cost is not None else 'unknown (no prices)'}**"
        + (f" at ${prices['input']:g} / ${prices['output']:g} per million tokens" if prices else ""))
    st.markdown(f"Anthropic request id: `{call.get('api_request_id') or 'none'}` · "
                f"Draft request id: `{call['request_id']}`")

    # Show that this call belongs to a real log.jsonl line.
    log_line = call.get("log_line")
    linked = None
    if log_line and LOG_FILE.exists():
        with LOG_FILE.open(encoding="utf-8") as f:
            for i, line in enumerate(f, 1):
                if i == log_line:
                    linked = json.loads(line)
                    break
    if linked and linked["timestamp"] == call.get("log_timestamp"):
        st.success(f"Linked to runs/log.jsonl line {log_line} ({linked['timestamp']}, "
                   f"{linked['input_tokens']:,} in / {linked['output_tokens']:,} out for the whole draft).",
                   icon=":material/link:")
    else:
        st.warning("Couldn't find the matching line in runs/log.jsonl.", icon=":material/link_off:")
    if call.get("error"):
        st.error(call["error"], title="The call failed")

    part = st.segmented_control("Show", ["Request", "Response"], default="Response", required=True,
                                key="act_part", label_visibility="collapsed")
    if part == "Request":
        st.json(call.get("request"), expanded=2)
    else:
        st.json(call.get("response") or {"response": None}, expanded=3)
