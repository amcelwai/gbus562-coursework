"""Trainer Booking Assistant: Streamlit approval page.

Run from the repo root:
    .venv/bin/streamlit run capstone/app.py
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import streamlit as st

import tools
from agent import MODEL, handle_email, parse_sent

INBOX = tools.DATA_DIR / "inbox"
GYMS = list(tools.GYM_INFO["gyms"])

st.set_page_config(page_title="Trainer Booking Assistant", layout="wide")
st.title("Trainer Booking Assistant")
st.caption(f"Drafts a reply and a calendar change for each booking email. Nothing is saved until you approve. Model: {MODEL}")


def subject_of(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.lower().startswith("subject:"):
            return line.split(":", 1)[1].strip()
    return path.stem


# ------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Email")
    source = st.radio("Source", ["Sample inbox", "Paste an email"], horizontal=True)
    if source == "Sample inbox":
        files = sorted(INBOX.glob("*.txt"))
        choice = st.selectbox("Pick an email", files, format_func=lambda p: f"{p.stem[:2]} · {subject_of(p)}")
        email_text = choice.read_text(encoding="utf-8") if choice else ""
    else:
        email_text = st.text_area(
            "Paste the email (keep the From: and Sent: lines)", height=260,
            placeholder="From: Name <name@example.com>\nSent: Wednesday, December 2, 2026 10:00 AM\n"
                        "Subject: ...\n\nHi Andrew, ...")

    st.divider()
    st.header("Approved changes")
    approved = tools.load_approved()
    if approved:
        for c in approved:
            st.write(f"✅ {c['action']} · {c['client_name']} · {c['when']} · {c['gym']}")
        if st.button("Reset approved changes"):
            tools.reset_approved()
            st.rerun()
    else:
        st.caption("None yet. The sample calendar is unchanged.")

st.subheader("Client email")
st.code(email_text or "(no email yet)", language=None, wrap_lines=True)

if st.button("Draft reply", type="primary", disabled=not email_text.strip()):
    try:
        parse_sent(email_text)
    except ValueError as exc:
        st.error(str(exc))
    else:
        with st.spinner("Claude is checking the calendar and drafting..."):
            st.session_state.result = handle_email(email_text)
            st.session_state.result_email = email_text
            st.session_state.editing = False
            st.session_state.approved_now = None

result = st.session_state.get("result")
if result and st.session_state.get("result_email") != email_text:
    st.info("You picked a different email. Click Draft reply to draft it.")
    result = None

# ------------------------------------------------------------- draft view
if result:
    st.caption(f"Sent time used for all rules: {result['as_of']} · {result['input_tokens']:,} input / "
               f"{result['output_tokens']:,} output tokens · {result['seconds']}s across Claude calls")
    draft = result["draft"]

    if result["error"]:
        st.error(f"Couldn't draft this one: {result['error']}")
    elif draft["category"] == "not_booking":
        st.warning(f"**Not a booking. Handle this one yourself.**\n\n{draft.get('note_for_andrew', '')}")
    elif st.session_state.get("approved_now"):
        st.success("Approved and saved to the calendar. Copy the reply below and send it.")
        st.code(st.session_state.approved_now, language=None, wrap_lines=True)
    else:
        editing = st.session_state.get("editing", False)
        if draft.get("note_for_andrew"):
            st.info(draft["note_for_andrew"])
        left, right = st.columns(2)

        with left:
            st.subheader("Draft reply")
            if editing:
                reply = st.text_area("Reply", draft["reply"], height=320, key="edit_reply")
            else:
                reply = draft["reply"]
                st.text(reply)

        edited_changes = []
        with right:
            st.subheader("Proposed calendar change")
            if not draft["changes"]:
                st.write("No calendar change. The reply offers other times or explains why not.")
            for i, ch in enumerate(draft["changes"]):
                ch = dict(ch)
                with st.container(border=True):
                    st.markdown(f"**{ch['action'].upper()}** · {ch['client_name']}")
                    if ch["action"] == "move":
                        st.write(f"From: {tools.nice_time(tools.parse_time(ch['old_start']))} at {ch['old_gym']}")
                    if editing and ch["action"] in ("add", "move"):
                        start = tools.parse_time(ch["start"])
                        gym = st.selectbox("Gym", GYMS, index=GYMS.index(ch["gym"]), key=f"gym{i}")
                        day = st.date_input("Date", start.date(), key=f"date{i}")
                        at = st.time_input("Start time", start.time(), step=1800, key=f"time{i}")
                        focus = st.text_input("Session focus", ch.get("focus", ""), key=f"focus{i}")
                        new_start = datetime.combine(day, at)
                        ch.update(gym=gym, start=tools.fmt_time(new_start), focus=focus,
                                  when=tools.nice_time(new_start), gym_name=tools.GYM_INFO["gyms"][gym]["name"])
                    else:
                        label = "Cancelling" if ch["action"] == "cancel" else "When"
                        st.write(f"{label}: **{ch['when']}**")
                        st.write(f"Gym: **{ch['gym_name']}**")
                        if ch["action"] != "cancel":
                            st.write(f"Focus: {ch.get('focus') or '-'}")
                    st.write(f"Fee: **${ch['fee']}** · {ch['fee_reason']}")
                edited_changes.append(ch)

        # Re-check edited times against the rules before saving.
        problems = []
        if editing:
            ctx = tools.Context(as_of=tools.parse_time(result["as_of"]))
            for ch in edited_changes:
                if ch["action"] in ("add", "move"):
                    check = tools.check_availability(ctx, ch["start"], ch["gym"],
                                                     ignore_session_id=ch.get("session_id"))
                    if not check["available"]:
                        problems.append(f"{ch['client_name']} {ch['when']}: " + " ".join(check["reasons"]))
        override = False
        if problems:
            st.error("Your edits break a rule:\n\n" + "\n\n".join(problems))
            override = st.checkbox("Save anyway")

        b1, b2, _ = st.columns([1, 1, 4])
        if b1.button("Approve", type="primary", disabled=bool(problems) and not override):
            for ch in edited_changes:
                tools.apply_change(ch)
            st.session_state.approved_now = reply
            st.session_state.editing = False
            st.rerun()
        if b2.button("Discard edits" if editing else "Edit"):
            if editing:  # drop the edit boxes so they start fresh next time
                for key in [k for k in st.session_state if k.startswith(("edit_reply", "gym", "date", "time", "focus"))]:
                    del st.session_state[key]
            st.session_state.editing = not editing
            st.rerun()

    with st.expander("What Claude looked up"):
        for step in result["trace"]:
            st.markdown(f"**{step['tool']}** `{step['input']}`")
            st.json(step["result"], expanded=False)
