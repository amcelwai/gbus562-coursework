"""Shared look and helpers for every page: card CSS, gym colors, live refresh."""

from __future__ import annotations

from datetime import timedelta
from html import escape

import streamlit as st

import tools

GYMS = list(tools.GYM_INFO["gyms"])
GYM_COLORS = {g: info["color"] for g, info in tools.GYM_INFO["gyms"].items()}
RED = "#DC2626"

# Files whose changes should show up without reloading the page.
WATCHED_FILES = [tools.CALENDAR_FILE]


def gym_label(gym: str) -> str:
    return tools.GYM_INFO["gyms"][gym]["neighborhood"]


def time_range(start: str) -> str:
    """'2026-12-10T17:00' -> '5:00–6:00 PM'."""
    begin = tools.parse_time(start)
    end = begin + timedelta(minutes=tools.SESSION_MINUTES)
    first = begin.strftime("%-I:%M")
    if begin.strftime("%p") != end.strftime("%p"):
        first += begin.strftime(" %p")
    return f"{first}–{end.strftime('%-I:%M %p')}"


def inject_css() -> None:
    """Light card styling. One spacing step (0.25rem multiples) and one type scale."""
    gym_rules = "\n".join(
        f'[class*="st-key-sess-{g}-"] {{ border-left: 4px solid {c} !important; }}'
        for g, c in GYM_COLORS.items())
    st.html(f"""<style>
:root {{ --space: 0.25rem; }}
h1 {{ font-size: 1.75rem !important; font-weight: 700 !important; }}
h2 {{ font-size: 1.375rem !important; font-weight: 600 !important; }}
h3 {{ font-size: 1.125rem !important; font-weight: 600 !important; }}
[class*="st-key-sess-"] {{
  background: #FFFFFF; border-radius: 0.75rem !important;
  padding: calc(var(--space) * 3) !important; gap: var(--space) !important;
  box-shadow: 0 1px 2px rgba(17, 24, 39, 0.05);
}}
{gym_rules}
[class*="st-key-sess-"][class*="-cancelled"] {{ border-left-color: {RED} !important; opacity: 0.75; }}
[class*="st-key-sess-"] p {{ margin-bottom: 0; }}
</style>""")


def legend_html() -> str:
    items = "".join(
        f'<span style="display:inline-flex;align-items:center;gap:0.375rem;margin-right:1rem">'
        f'<span style="width:0.75rem;height:0.75rem;border-radius:999px;background:{c}"></span>'
        f'{escape(gym_label(g))}</span>'
        for g, c in GYM_COLORS.items())
    items += (f'<span style="display:inline-flex;align-items:center;gap:0.375rem">'
              f'<span style="width:0.75rem;height:0.75rem;border-radius:999px;background:{RED}"></span>'
              f'Cancelled</span>')
    return f'<div style="font-size:0.875rem;color:#4B5563">{items}</div>'


def data_stamp() -> tuple:
    return tuple(p.stat().st_mtime_ns if p.exists() else 0 for p in WATCHED_FILES)


def mark_seen() -> None:
    """Call after this session writes a data file, so it doesn't redraw twice."""
    st.session_state.data_stamp = data_stamp()


@st.fragment(run_every="3s")
def watch_for_changes() -> None:
    """Redraw the page when a data file changes (approvals or edits in another tab)."""
    stamp = data_stamp()
    seen = st.session_state.get("data_stamp")
    st.session_state.data_stamp = stamp
    if seen is not None and seen != stamp:
        st.rerun()


