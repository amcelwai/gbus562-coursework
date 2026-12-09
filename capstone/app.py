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
        st.Page("app_pages/calendar.py", title="Calendar", icon=":material/calendar_month:", default=True,
                help="Month, week and day views of every session. Add, edit, reschedule or cancel by hand."),
        st.Page("app_pages/approvals.py", url_path="approvals",
                title=f"Approvals ({pending})" if (pending := approvals.pending_count()) else "Approvals",
                icon=":material/inbox:",
                help="Every client email with its status. Draft replies with Claude, then approve, edit or "
                     "reject them. Sent replies are in the Sent folder."),
    ],
    position="sidebar",
)

with st.sidebar:
    st.caption("Trainer Booking Assistant")

st.title(page.title.split(" (")[0], anchor=False)
ui.watch_for_changes()
page.run()
