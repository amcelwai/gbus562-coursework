"""Trainer Booking Assistant: Streamlit entry point (navigation and shared look).

Run from the repo root:
    .venv/bin/streamlit run capstone/app.py
"""

from __future__ import annotations

import streamlit as st

import ui

st.set_page_config(page_title="Trainer Booking Assistant", page_icon=":material/fitness_center:",
                   layout="wide")
ui.inject_css()

page = st.navigation(
    [
        st.Page("app_pages/calendar.py", title="Calendar", icon=":material/calendar_month:", default=True,
                help="Month, week and day views of every session. Add, edit, reschedule or cancel by hand."),
        st.Page("app_pages/drafts.py", title="Drafts", icon=":material/mail:",
                help="Pick or paste a client email and have Claude draft a reply and calendar change."),
    ],
    position="sidebar",
)

with st.sidebar:
    st.caption("Trainer Booking Assistant")

st.title(page.title, anchor=False)
ui.watch_for_changes()
page.run()
