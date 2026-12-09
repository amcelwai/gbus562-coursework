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
WATCHED_FILES = [tools.CALENDAR_FILE, tools.DATA_DIR / "approvals.json", tools.DATA_DIR / "sent.json",
                 tools.DATA_DIR / "inbox", tools.DATA_DIR / "settings.json", tools.HERE / "runs" / "calls.jsonl"]


def md_escape(text: str) -> str:
    """Escape Markdown so names and subjects show as plain text."""
    for ch in "\\`*_{}[]<>()#+-.!|$~:":
        text = text.replace(ch, "\\" + ch)
    return text


def money(amount: float | None) -> str:
    """$1,234.56, or $0.0123 for amounts under a dollar."""
    if amount is None:
        return "–"
    return f"${amount:,.2f}" if amount >= 1 or amount == 0 else f"${amount:.4f}"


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
    chg_rules = "\n".join(
        f'[class*="st-key-chg-{g}-"] {{ border-left: 4px solid {c} !important; }}'
        for g, c in GYM_COLORS.items())
    st.html(f"""<style>
:root {{ --space: 0.25rem; }}
h1 {{ font-size: 1.75rem !important; font-weight: 700 !important; }}
h2 {{ font-size: 1.375rem !important; font-weight: 600 !important; }}
h3 {{ font-size: 1.125rem !important; font-weight: 600 !important; }}
[class*="st-key-sess-"] {{
  background: #FFFFFF; border-radius: 0.75rem !important;
  box-shadow: 0 1px 2px rgba(17, 24, 39, 0.05);
}}
[class*="st-key-week-"] [class*="st-key-sess-"] {{ padding: 0.75rem !important; }}
[class*="st-key-week-"] [class*="st-key-sess-"] p {{ overflow-wrap: normal; word-break: normal; }}
{gym_rules}
[class*="st-key-sess-"][class*="-cancelled"] {{ border-left-color: {RED} !important; opacity: 0.75; }}
[class*="st-key-mail-"], [class*="st-key-sent-"], [class*="st-key-chg-"], [class*="st-key-stat-"],
[class*="st-key-call-detail"], [class*="st-key-panel-"] {{
  background: #FFFFFF; border-radius: 0.75rem !important;
}}
[class*="st-key-mail-"][class*="-selected"] {{ border: 2px solid #16A34A !important; }}
[class*="st-key-chg-cancel-"] {{ border-left: 4px solid {RED} !important; }}
{chg_rules}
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


def session_card(s: dict, on_edit=None, show_date: bool = False, compact: bool = False) -> None:
    """One session as a card: time, client, gym and focus, color-coded by gym."""
    client = tools.client_by_id(s["client_id"])
    name = client["name"] if client else s["client_id"]
    cancelled = s["status"] == "cancelled"
    key = f"sess-{s['gym']}-{s['id']}" + ("-cancelled" if cancelled else "")
    with st.container(border=True, key=key):
        when = time_range(s["start"])
        if compact:
            when = tools.parse_time(s["start"]).strftime("%-I:%M %p")
        if show_date:
            when = f"{tools.parse_time(s['start']):%a %b %-d} · {when}"
        st.markdown((f"~~{when}~~" if cancelled else f"**{when}**") + f"  \n{md_escape(name)}")
        st.caption(f"{gym_label(s['gym'])} · {s.get('focus') or 'No focus yet'}")
        updated = s.get("updated") or {}
        badge = None
        if cancelled:
            badge = ("Cancelled", "red", None)
        elif updated.get("by") == "approval":
            badge = ("Approved", "green", ":material/check:")
        elif updated.get("by") == "manual":
            badge = ("Edited", "gray", None)
        if badge or on_edit:
            with st.container(horizontal=True, gap="small", vertical_alignment="center"):
                if badge:
                    st.badge(badge[0], color=badge[1], icon=badge[2])
                if on_edit:
                    st.button("" if compact else "Edit", icon=":material/edit:", type="tertiary",
                              key=f"edit-{s['id']}", on_click=on_edit, args=(s["id"],),
                              help=f"Edit, reschedule or cancel {name}'s session")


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


