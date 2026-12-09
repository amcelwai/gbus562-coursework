"""Approvals: the inbox with statuses, drafting on click, approve / edit / reject, and Sent.

Drafting runs only when Andrew clicks Draft or Draft all new (each draft calls
Claude and adds one line to runs/log.jsonl). Approve, Edit then send and
Reject never call Claude.
"""

from __future__ import annotations

from datetime import date, datetime, time

import streamlit as st

import approvals
import email_service
import tools
import ui
from agent import parse_sent

BADGES = {
    "new": ("blue", ":material/mark_email_unread:"),
    "pending": ("orange", ":material/pending_actions:"),
    "approved": ("green", ":material/check_circle:"),
    "edited_sent": ("green", ":material/edit_note:"),
    "rejected": ("gray", ":material/block:"),
    "not_booking": ("violet", ":material/flag:"),
}
FILTERS = {
    "All": None,
    "New": {"new"},
    "Pending": {"pending"},
    "Done": {"approved", "edited_sent", "rejected"},
    "Not a booking": {"not_booking"},
}
ACTIONS = {"add": "Book new session", "move": "Reschedule", "cancel": "Cancel session"}

st.session_state.setdefault("appr_folder", "Inbox")
st.session_state.setdefault("appr_filter", "All")

if note := st.session_state.pop("appr_toast", None):
    st.toast(note, icon=":material/check_circle:")


# ------------------------------------------------------------------ helpers

def sent_label(e: email_service.Email) -> str:
    try:
        return parse_sent(e.text).strftime("%a %b %-d, %-I:%M %p")
    except ValueError:
        return e.sent_raw or "No Sent time"


def claude_error(detail: str) -> str:
    """A plain-English message for a failed draft."""
    if detail.startswith("NotFoundError"):
        return "Claude didn't recognize the model. Check the model in Settings, then try again."
    if detail.startswith(("AuthenticationError", "PermissionDeniedError")):
        return "Claude rejected the API key. Check the key, then try again."
    if detail.startswith("RateLimitError"):
        return "Claude is busy (rate limit). Wait a minute and try again."
    return "Couldn't reach Claude. Try again."


def badge(status: str) -> None:
    color, icon = BADGES[status]
    st.badge(approvals.STATUS_LABELS[status], color=color, icon=icon)


def select(email_id: str) -> None:
    st.session_state.appr_selected = email_id


def done(message: str) -> None:
    st.session_state.appr_toast = message
    ui.mark_seen()
    st.rerun()


def run_draft(e: email_service.Email) -> None:
    with st.spinner("Drafting reply… Claude is checking the calendar."):
        record = approvals.draft(e)
    status = approvals.status_of(record)
    if record.get("last_error"):
        st.session_state.appr_toast = None
        ui.mark_seen()
        st.rerun()
    done({"pending": "Draft ready for your approval.",
          "not_booking": "Flagged: not a booking."}.get(status, "Drafted."))


def show_on_calendar(start: str) -> None:
    st.session_state.cal_anchor = tools.parse_time(start).date()
    st.session_state.cal_view = "Week"
    st.switch_page("app_pages/calendar.py")


# ------------------------------------------------------------------ dialogs

@st.dialog("Draft all new emails")
def draft_all_dialog(ids: list[str]) -> None:
    n = len(ids)
    st.write(f"This drafts **{n}** email{'s' * (n != 1)}. Each draft calls Claude, costs money and adds a "
             "line to the run log.")
    with st.container(horizontal=True):
        go = st.button(f"Draft {n} email{'s' * (n != 1)}", type="primary", icon=":material/auto_awesome:",
                       key="draft-all-go")
        if st.button("Not now", type="tertiary", key="draft-all-cancel"):
            st.rerun()
    if go:
        bar = st.progress(0.0, text="Drafting…")
        failed = 0
        for i, email_id in enumerate(ids):
            e = email_service.get_email(email_id)
            bar.progress(i / n, text=f"Drafting {i + 1} of {n}: {e.subject}")
            failed += bool(approvals.draft(e, batch=True).get("last_error"))
        bar.progress(1.0, text="Done")
        done(f"Drafted {n - failed} of {n}." + (f" {failed} failed: open them to try again." if failed else ""))


@st.dialog("Approve all pending drafts", width="medium")
def approve_all_dialog(ids: list[str]) -> None:
    records = approvals.load()
    ready, skip = approvals.approve_all_plan(ids)
    n = len(ready)
    if ready:
        st.write(f"This sends **{n}** repl{'ies' if n != 1 else 'y'} exactly as drafted and saves "
                 "their calendar changes. Each one is checked against the calendar again first.")
        for eid in ready:
            e = email_service.get_email(eid)
            changes = records[eid].get("changes", [])
            what = " · ".join(f"{c['action'].title()} {tools.nice_time(tools.parse_time(c['start']))}"
                              for c in changes) or "Reply only"
            st.markdown(f"- **{ui.md_escape(approvals.display_name(e))}** · {ui.md_escape(e.subject)}: {what}")
    else:
        st.info("None of the pending drafts can be sent without your review.", icon=":material/info:")
    if skip:
        st.markdown("**Left for you to review**")
        for eid, reason in skip.items():
            e = email_service.get_email(eid)
            st.markdown(f"- **{ui.md_escape(approvals.display_name(e))}** · {ui.md_escape(e.subject)}: "
                        f":red[{ui.md_escape(reason)}]")
    with st.container(horizontal=True):
        go = st.button(f"Approve & send {n}", type="primary", icon=":material/done_all:",
                       disabled=not ready, key="approve-all-go")
        if st.button("Not now", type="tertiary", key="approve-all-cancel"):
            st.rerun()
    if go:
        with st.spinner("Sending…"):
            sent, skipped = approvals.approve_all(ready)
        left = len(skipped) + len(skip)   # failed at send time + set aside in the preview
        done(f"Approved and sent {len(sent)}." +
             (f" {left} left pending for you to review." if left else ""))


@st.dialog("Simulate incoming email", width="medium")
def simulate_dialog() -> None:
    st.caption("Saves a new email to the inbox in the same format as the samples. It isn't drafted until "
               "you click Draft. Time rules use the Sent time you enter here.")
    with st.form("simulate-form", border=False):
        with st.container(horizontal=True):
            name = st.text_input("From name", placeholder="Jordan Avery", key="sim-name")
            address = st.text_input("From email", placeholder="jordan.avery@example.com", key="sim-email")
        with st.container(horizontal=True):
            sent_day = st.date_input("Sent date", date.today(), format="MM/DD/YYYY", key="sim-date")
            sent_time = st.time_input("Sent time", time(9, 0), step=300, key="sim-time")
        subject = st.text_input("Subject", key="sim-subject")
        body = st.text_area("Message", height=180, key="sim-body",
                            placeholder="Hi Andrew,\n\nCould I book …")
        submitted = st.form_submit_button("Save to inbox", type="primary", icon=":material/forward_to_inbox:")
    if submitted:
        try:
            e = email_service.save_incoming(name, address, datetime.combine(sent_day, sent_time), subject, body)
        except ValueError as exc:
            st.error(str(exc), title="Couldn't save the email")
        else:
            st.session_state.appr_selected = e.id
            st.session_state.appr_filter = "All"
            done(f"Saved {e.id} to the inbox.")


@st.dialog("Reject this draft?")
def reject_dialog(email_id: str) -> None:
    st.write("Nothing will be saved to the calendar and no reply will be sent.")
    with st.container(horizontal=True):
        if st.button("Reject", icon=":material/block:", key="reject-go"):
            approvals.reject(email_id)
            done("Draft rejected. Nothing was saved or sent.")
        if st.button("Keep it", type="tertiary", key="reject-cancel"):
            st.rerun()


# ------------------------------------------------------------------ detail panel

def change_fields(ch: dict, email_key: str, i: int, editing: bool) -> dict:
    """Show one proposed change as clear fields; in edit mode, gym/date/time/focus are editable."""
    ch = dict(ch)
    cancel = ch["action"] == "cancel"
    with st.container(border=True, key=f"chg-{'cancel' if cancel else ch['gym']}-{email_key}-{i}"):
        st.markdown(f"**{ACTIONS[ch['action']]}** · {ui.md_escape(ch['client_name'])}")
        if editing and not cancel:
            k = f"{email_key}-{i}"
            start = tools.parse_time(ch["start"])
            gym = st.segmented_control("Gym", ui.GYMS, default=ch["gym"], required=True,
                                       format_func=ui.gym_label, key=f"ed-gym-{k}")
            with st.container(horizontal=True):
                day = st.date_input("Date", start.date(), format="MM/DD/YYYY", key=f"ed-date-{k}")
                at = st.time_input("Start", start.time(), step=1800, key=f"ed-time-{k}")
            focus = st.text_input("Focus", ch.get("focus", ""), key=f"ed-focus-{k}")
            new_start = datetime.combine(day, at)
            ch.update(gym=gym, start=tools.fmt_time(new_start), focus=focus, when=tools.nice_time(new_start),
                      gym_name=tools.GYM_INFO["gyms"][gym]["name"])
        start = tools.parse_time(ch["start"])
        rows = [("Client", ch["client_name"]),
                ("Gym", f"{ui.gym_label(ch['gym'])} ({ch['gym_name']})"),
                ("Date", f"{start:%A, %B %-d, %Y}"),
                ("Time", ui.time_range(ch["start"]))]
        if ch["action"] == "move":
            rows.insert(1, ("Was", f"{tools.nice_time(tools.parse_time(ch['old_start']))} at "
                                   f"{ui.gym_label(ch['old_gym'])}"))
        if not cancel:
            rows.append(("Focus", ch.get("focus") or "None suggested"))
        fee = f"${ch['fee']}" if ch["fee"] else "No fee"
        rows.append(("Fee", f"{fee} · {ch['fee_reason']}" if ch.get("fee_reason") else fee))
        st.markdown("  \n".join(f"{label}: **{ui.md_escape(str(value))}**" for label, value in rows))
    return ch


def reply_mismatch(rec: dict, reply: str, edited_changes: list[dict]) -> list[str]:
    """Warn when a booking's time or gym was edited but the reply is still Claude's text,
    so the client would be told the old time or gym."""
    if reply.strip() != (rec.get("reply") or "").strip():
        return []    # you edited the reply too
    out = []
    for before, after in zip(rec.get("changes", []), edited_changes):
        if after["action"] == "cancel" or (before["start"], before["gym"]) == (after["start"], after["gym"]):
            continue
        was = f"{tools.nice_time(tools.parse_time(before['start']))} at {ui.gym_label(before['gym'])}"
        now = f"{tools.nice_time(tools.parse_time(after['start']))} at {ui.gym_label(after['gym'])}"
        out.append(f"You changed {after['client_name']}'s booking from {was} to {now}, but the reply "
                   f"hasn't been edited, so it may still say {was}. Update the reply to match.")
    return out


def pending_panel(e: email_service.Email, rec: dict) -> None:
    result = rec["result"]
    note = result["draft"].get("note_for_andrew", "")
    rev = rec.get("drafted_at", "")
    edit_key = f"editing-{e.id}-{rev}"
    editing = st.session_state.get(edit_key, False)

    if rec.get("redraft_error"):
        st.error(claude_error(rec["redraft_error"]), title="Redraft failed: the earlier draft is still here",
                 icon=":material/cloud_off:")
    if history := rec.get("history"):
        last = history[-1]
        st.info(f"This is a new draft. The earlier one was replaced because: {last['replaced_because']}",
                title="Redrafted with an alternate", icon=":material/autorenew:")
        with st.expander(f"Earlier draft{'s' * (len(history) != 1)} ({len(history)})"):
            for h in reversed(history):
                stamp = lambda iso: datetime.fromisoformat(iso).strftime("%b %-d at %-I:%M %p")
                st.caption(f"Drafted {stamp(h['drafted_at']) if h.get('drafted_at') else 'earlier'} · "
                           f"replaced {stamp(h['replaced_at'])}")
                st.text(h["reply"])
    if rec.get("blocked"):
        st.error(f"{note}\n\nWrite a reply yourself and use Edit then send, or reject it.",
                 title="The guardrail blocked this draft", icon=":material/gpp_bad:")
    elif note:
        st.info(note, icon=":material/smart_toy:")

    reply = st.text_area("Draft reply", rec.get("reply", ""), height=260, key=f"reply-{e.id}-{rev}",
                         help="You can edit the reply before sending.")

    st.markdown("**Proposed calendar change**")
    changes = rec.get("changes", [])
    if not changes:
        st.caption("No calendar change. The reply offers other times or explains why not.")
    edited_changes = [change_fields(ch, e.id, i, editing) for i, ch in enumerate(changes)]

    check = approvals.recheck(rec, edited_changes)
    mismatch = reply_mismatch(rec, reply, edited_changes)
    if check.errors:
        st.error("\n".join(f"- {x}" for x in check.errors), title="Not available any more",
                 icon=":material/event_busy:")
        st.caption("The calendar changed after this draft was written. Ask Claude for a new draft with "
                   "another time, edit the time yourself, or reject it.")
        if not editing and st.button("Redraft with another time", type="primary", icon=":material/autorenew:",
                                     key=f"redraft-alt-{e.id}",
                                     help="Claude checks the current calendar and writes a new reply with an "
                                          "alternate. This calls Claude and adds a line to the run log."):
            with st.spinner("Redrafting… Claude is checking the calendar for another time."):
                new = approvals.redraft(e, check.errors[0])
            if new.get("redraft_error"):
                st.session_state.appr_toast = None
                ui.mark_seen()
                st.rerun()
            done("New draft ready." if approvals.status_of(new) == "pending" else
                 "Redrafted: Claude flagged it as not a booking.")
    confirm = False
    warnings = check.warnings + mismatch
    if warnings:
        st.warning("\n".join(f"- {x}" for x in warnings), title="Check these before sending",
                   icon=":material/schedule:")
        confirm = st.checkbox("Send anyway", key=f"confirm-{e.id}-{rev}")

    can_send = check.ok and bool(reply.strip()) and (confirm or not warnings)
    with st.container(horizontal=True):
        if editing:
            send = st.button("Send edited", type="primary", icon=":material/send:", disabled=not can_send,
                             key=f"send-edited-{e.id}")
            st.button("Stop editing", key=f"stop-edit-{e.id}",
                      on_click=lambda: st.session_state.update({edit_key: False}))
        else:
            send = st.button("Approve & send", type="primary", icon=":material/send:", disabled=not can_send,
                             key=f"approve-{e.id}")
            st.button("Edit then send", icon=":material/edit:", key=f"edit-{e.id}",
                      on_click=lambda: st.session_state.update({edit_key: True}))
        st.button("Reject", icon=":material/block:", key=f"reject-{e.id}",
                  on_click=lambda: st.session_state.update(appr_dialog=("reject", e.id)))
    if not reply.strip():
        st.caption("Write a reply to send it.")

    if send:
        try:
            approvals.approve(e.id, reply, edited_changes, edited=editing, confirm_warnings=confirm)
        except ValueError as exc:
            st.error(str(exc), title="Couldn't send")
        else:
            st.session_state.pop(edit_key, None)
            what = f" and saved {len(edited_changes)} calendar change{'s' * (len(edited_changes) != 1)}" \
                if edited_changes else ""
            done(f"Reply to {approvals.display_name(e)} moved to Sent{what}.")

    with st.expander("What Claude looked up"):
        for step in result.get("trace", []):
            st.markdown(f"**{step['tool']}** `{step['input']}`")
            st.json(step["result"], expanded=False)


def sent_panel(rec: dict) -> None:
    message = next((m for m in email_service.list_sent() if m["id"] == rec.get("sent_id")), None)
    when = datetime.fromisoformat(rec["approved_at"]).strftime("%b %-d at %-I:%M %p")
    st.success(f"Sent {when}." + (" You edited this reply before sending." if rec["status"] == "edited_sent" else ""),
               title="Reply sent", icon=":material/send:")
    with st.container(border=True):
        st.text(rec.get("final_reply", ""))
    for i, s in enumerate(rec.get("sessions", [])):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"{ACTIONS[s['action']]}: **{tools.nice_time(tools.parse_time(s['start']))}** at "
                        f"{ui.gym_label(s['gym'])} · session {s['session_id']}")
            if st.button("View on calendar", icon=":material/calendar_month:", type="tertiary",
                         key=f"cal-link-{rec.get('sent_id')}-{i}"):
                show_on_calendar(s["start"])
    if not message:
        st.caption("The Sent folder was cleared.")


def detail(e: email_service.Email, rec: dict | None) -> None:
    status = approvals.status_of(rec)
    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            badge(status)
            st.space("stretch")
            st.caption(f"Sent {sent_label(e)}")
        st.subheader(e.subject, anchor=False)
        st.caption(f"From {e.from_name} <{e.from_email}> · {e.id}")
        with st.expander("Original email", expanded=status in ("new", "not_booking", "pending")):
            st.text(e.text)

        if status == "new":
            if rec and rec.get("error_kind") == "email":
                st.error(rec["last_error"], title="This email can't be drafted", icon=":material/error:")
            elif rec and rec.get("error_kind") == "setup":
                st.error(rec["last_error"], title="Claude isn't set up", icon=":material/key_off:")
            elif rec and rec.get("last_error"):
                st.error(claude_error(rec["last_error"]), title="Draft failed", icon=":material/cloud_off:")
                st.caption(rec["last_error"])
            if st.button("Draft reply", type="primary", icon=":material/auto_awesome:", key=f"draft-{e.id}"):
                run_draft(e)
            st.caption("Drafting calls Claude (it costs money) and adds a line to the run log.")
        elif status == "not_booking":
            kind, _ = approvals.sender_kind(e)
            title = {"unknown": approvals.sender_label(e), "new": "New customer: handle yourself"}.get(
                kind, "Not a booking: handle yourself")
            icon = {"unknown": ":material/gpp_maybe:", "new": ":material/person_add:"}.get(kind, ":material/flag:")
            st.warning(rec.get("reason") or "Not a booking request.", title=title, icon=icon)
            if kind == "unknown":
                st.caption(f"This came from {e.from_email}, not the address on file. Check with the client at "
                           "their usual address before changing anything.")
            st.caption("No reply was drafted. Reply from your own email, then mark it as handled.")
            if rec.get("handled_at"):
                when = datetime.fromisoformat(rec["handled_at"]).strftime("%b %-d at %-I:%M %p")
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.badge(f"Handled {when}", color="green", icon=":material/check:")
                    if st.button("Undo", type="tertiary", key=f"unhandle-{e.id}"):
                        approvals.mark_handled(e.id, False)
                        done("Moved back to your to-do list.")
            elif st.button("Mark as handled", type="primary", icon=":material/task_alt:", key=f"handle-{e.id}"):
                approvals.mark_handled(e.id)
                done(f"Marked {approvals.display_name(e)}'s email as handled.")
        elif status == "pending":
            pending_panel(e, rec)
        elif status in ("approved", "edited_sent"):
            sent_panel(rec)
        elif status == "rejected":
            st.info("Rejected. Nothing was saved or sent.", icon=":material/block:")
            if st.button("Draft again", icon=":material/auto_awesome:", key=f"redraft-{e.id}"):
                run_draft(e)
            st.caption("Drafting again calls Claude and adds a line to the run log.")


# ------------------------------------------------------------------ page

folder = st.segmented_control(
    "Folder", ["Inbox", "Sent"], key="appr_folder", required=True, persist_state="session",
    format_func=lambda f: {"Inbox": ":material/inbox: Inbox", "Sent": ":material/send: Sent"}[f],
    label_visibility="collapsed")

if folder == "Sent":
    sent = email_service.list_sent()
    if not sent:
        st.info("No sent replies yet. Approve a draft and its reply shows up here.", icon=":material/send:")
    for m in sent:
        with st.container(border=True, key=f"sent-{m['id']}"):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown(f"**{ui.md_escape(m['subject'])}**")
                st.space("stretch")
                st.caption(datetime.fromisoformat(m["sent_at"]).strftime("%b %-d, %-I:%M %p"))
            st.caption(f"To {m['to']} · in reply to {m['in_reply_to']}")
            if not m["sessions"]:
                st.caption("No linked session (no calendar change).")
            for i, s in enumerate(m["sessions"]):
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.markdown(f"{ACTIONS[s['action']]}: **{tools.nice_time(tools.parse_time(s['start']))}** "
                                f"at {ui.gym_label(s['gym'])} · session {s['session_id']}")
                    if st.button("View on calendar", icon=":material/calendar_month:", type="tertiary",
                                 key=f"sent-cal-{m['id']}-{i}"):
                        show_on_calendar(s["start"])
            with st.expander("Reply"):
                st.text(m["body"])
    st.stop()

emails = email_service.list_inbox()
records = approvals.load()
statuses = {e.id: approvals.status_of(records.get(e.id)) for e in emails}
new_ids = [eid for eid, s in statuses.items() if s == "new"]
pending_ids = [eid for eid, s in statuses.items() if s == "pending"]

with st.container(horizontal=True, vertical_alignment="center"):
    st.segmented_control("Show", list(FILTERS), key="appr_filter", required=True, persist_state="session",
                         label_visibility="collapsed")
    st.space("stretch")
    st.button(f"Draft all new ({len(new_ids)})", icon=":material/auto_awesome:", type="primary",
              disabled=not new_ids, key="draft-all",
              on_click=lambda: st.session_state.update(appr_dialog=("draft_all", None)))
    st.button(f"Approve all pending ({len(pending_ids)})", icon=":material/done_all:",
              disabled=not pending_ids, key="approve-all",
              on_click=lambda: st.session_state.update(appr_dialog=("approve_all", None)))
    st.button("Simulate incoming email", icon=":material/forward_to_inbox:", key="simulate",
              on_click=lambda: st.session_state.update(appr_dialog=("simulate", None)))

counts = {s: sum(v == s for v in statuses.values()) for s in approvals.STATUS_LABELS}
st.caption(" · ".join(f"{counts[s]} {approvals.STATUS_LABELS[s].lower()}" for s in approvals.STATUS_LABELS
                      if counts[s]) or "No emails")

wanted = FILTERS[st.session_state.appr_filter]
shown = [e for e in emails if wanted is None or statuses[e.id] in wanted]
selected = st.session_state.get("appr_selected")
if selected not in statuses:
    selected = None

left, right = st.columns([2, 3], gap="medium")
with left:
    if not emails:
        st.info("The inbox is empty. Use Simulate incoming email to add one.", icon=":material/inbox:")
    elif not shown:
        st.info({"Pending": "No pending approvals."}.get(st.session_state.appr_filter,
                                                        "No emails with this status."),
                icon=":material/inbox:")
    for e in shown:
        status = statuses[e.id]
        rec = records.get(e.id) or {}
        key = f"mail-{e.id.removesuffix('.txt')}" + ("-selected" if e.id == selected else "")
        with st.container(border=True, key=key):
            with st.container(horizontal=True, vertical_alignment="center", wrap=False):
                badge(status)
                st.space("stretch")
                st.button("Open", icon=":material/chevron_right:", type="tertiary", key=f"open-{e.id}",
                          on_click=select, args=(e.id,))
            st.markdown(f"**{ui.md_escape(approvals.display_name(e))}** · {ui.md_escape(e.subject)}")
            st.caption(sent_label(e))
            if status == "not_booking" and rec.get("reason"):
                st.caption(rec["reason"])
            if status == "not_booking":
                st.caption(":green[:material/check: Handled]" if rec.get("handled_at") else
                           (f"{approvals.sender_label(e)} · to do" if approvals.sender_label(e) else "To do"))
            if status == "new" and rec.get("last_error"):
                st.caption(":red[Last draft failed. Open it to try again.]")

with right:
    if selected:
        detail(email_service.get_email(selected), records.get(selected))
    else:
        with st.container(border=True):
            st.markdown("**Pick an email to open it.**")
            st.caption("New emails aren't drafted until you click Draft, because every draft calls Claude "
                       "and adds a line to the run log.")

# Dialogs open last, after the page behind them is drawn.
if pending_dialog := st.session_state.pop("appr_dialog", None):
    kind, arg = pending_dialog
    if kind == "draft_all":
        draft_all_dialog(new_ids)
    elif kind == "approve_all":
        approve_all_dialog(pending_ids)
    elif kind == "simulate":
        simulate_dialog()
    elif kind == "reject":
        reject_dialog(arg)
