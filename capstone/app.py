"""Trainer Booking Assistant: Streamlit entry point (navigation and shared look).

Run from the repo root:
    .venv/bin/streamlit run capstone/app.py
"""

from __future__ import annotations

import streamlit as st

import approvals
import ui

st.set_page_config(page_title="Trainer Booking Assistant", page_icon=":material/fitness_center:",
                   layout="wide")
ui.inject_css()

page = st.navigation(
    [
        st.Page("app_pages/dashboard.py", title="Dashboard", icon=":material/space_dashboard:", default=True,
                help="Today's sessions, emails waiting for your approval, and this week's AI spend."),
        st.Page("app_pages/calendar.py", url_path="calendar", title="Calendar", icon=":material/calendar_month:",
                help="Month, week and day views of every session. Add, edit, reschedule or cancel by hand."),
        st.Page("app_pages/approvals.py", url_path="approvals",
                title=f"Approvals ({pending})" if (pending := approvals.pending_count()) else "Approvals",
                icon=":material/inbox:",
                help="Every client email with its status. Draft replies with Claude, then approve, edit or "
                     "reject them. Sent replies are in the Sent folder."),
        st.Page("app_pages/activity.py", url_path="activity", title="AI Activity", icon=":material/monitoring:",
                help="Every Claude API call with tokens, latency and cost, plus totals for today, this week "
                     "and this month. Click a call to see the full request and response."),
        st.Page("app_pages/settings.py", url_path="settings", title="Settings", icon=":material/settings:",
                help="Choose the model, enter token prices, check the API key and reset the test data."),
    ],
    position="sidebar",
)

with st.sidebar:
    st.caption("Trainer Booking Assistant")

st.title(page.title.split(" (")[0], anchor=False)
ui.watch_for_changes()
page.run()
