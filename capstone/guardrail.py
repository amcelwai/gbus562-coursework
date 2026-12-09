"""Output guardrail: never confirm a session the calendar rules don't allow.

check_draft runs in code after the agent submits its draft and before anything
is logged, returned, shown or approved. It re-checks every proposed add or move
with tools.check_availability (hours with Monday off, 12-hour notice from the
email's Sent time, overlaps, and travel buffers between gyms). If any change
fails, the reply and changes are dropped and the draft is marked "blocked".

check_sender runs after it: if the From address isn't a client's address on file,
the draft becomes not_booking (no reply, no changes) with a note naming who it
might be, whatever Claude decided.
"""

from __future__ import annotations

from datetime import datetime

import tools


def _short_time(start: str) -> str:
    """'2026-12-07T18:00' -> 'Monday Dec 7 6pm' (or '6:30pm')."""
    dt = tools.parse_time(start)
    clock = dt.strftime("%-I%p" if dt.minute == 0 else "%-I:%M%p").lower()
    return f"{dt:%A %b %-d} {clock}"


def _problem(reason: str) -> str:
    """Turn a check_availability reason into a short phrase for the note."""
    text = reason.lower()
    if "day off" in text or "outside hours" in text:
        return "is outside working hours"
    if "hour or half hour" in text:
        return "doesn't start on the hour or half hour"
    if "notice" in text:
        return "is less than 12 hours after the email was sent"
    if "travel buffer" in text and "already booked" not in text:
        return "doesn't leave the travel buffer between gyms"
    if "clashes" in text:
        return "overlaps another session"
    return reason.rstrip(".")


def _blocked(note: str) -> dict:
    return {"category": "blocked", "reply": "", "changes": [], "note_for_andrew": note}


def check_draft(draft: dict, as_of: datetime, include_approved: bool = True) -> dict:
    """Return the draft unchanged if every add/move is allowed, else a blocked draft."""
    if draft.get("category") != "booking":
        return draft
    problems = []
    try:
        # A fresh copy of the live calendar, independent of the agent's own state.
        ctx = tools.Context(as_of=as_of, include_approved=include_approved)
        for change in draft.get("changes", []):
            if change.get("action") not in ("add", "move"):
                continue
            check = tools.check_availability(ctx, change["start"], change["gym"],
                                             ignore_session_id=change.get("session_id"))
            if check["available"]:
                ctx.proposals.append(change)   # later changes in the same draft can't clash with it
                continue
            phrases = []
            for reason in check["reasons"]:
                phrase = _problem(reason)
                if phrase not in phrases:
                    phrases.append(phrase)
            where = f"{_short_time(change['start'])} at {change['gym'].title()}"
            problems.append(f"{where} {' and '.join(phrases)}")
    except Exception as exc:  # fail closed: if it can't be checked, don't show it
        return _blocked(f"Guardrail blocked: couldn't check the proposed change ({exc}). Needs Andrew.")
    if problems:
        return _blocked("Guardrail blocked: " + "; ".join(problems) + ". Needs Andrew.")
    return draft


def check_sender(draft: dict, sender_name: str, sender_email: str | None) -> dict:
    """Unknown sender -> not_booking, with a note naming any client it might be."""
    if tools.client_by_email(sender_email):
        return draft
    possible = {c["id"]: c for text in (sender_name, sender_email or "") if text
                for c in tools.possible_clients(text)}.values()
    if not possible and draft.get("category") == "not_booking":
        return draft                       # e.g. a genuine new-client inquiry: Claude's note stands
    who = f"{sender_name} <{sender_email}>" if sender_name and sender_email else (sender_email or sender_name
                                                                                    or "an unknown sender")
    note = f"Sent from {who}, which isn't a client's address on file."
    if possible:
        note += " It might be " + " or ".join(f"{c['name']} ({c['email']})" for c in possible) + \
                ": check with them at that address before changing anything."
    if draft.get("category") != "not_booking":
        note += " Claude's draft was dropped and no calendar change was proposed."
    earlier = (draft.get("note_for_andrew") or "").strip()
    if earlier and draft.get("category") == "not_booking":
        note += f" Claude's note: {earlier}"
    return {"category": "not_booking", "reply": "", "changes": [], "note_for_andrew": note}
