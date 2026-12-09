"""Manual calendar edits from the Calendar page.

Everything here reads and writes the live calendar (data/calendar.json) through
tools.py. Nothing here calls Claude or writes to runs/log.jsonl.

Rules for manual edits:
- Overlaps and travel-buffer conflicts are blocked.
- Times outside working hours (Monday off, open to last start, :00/:30 starts)
  are only warnings: Andrew can save them anyway.
- The 12-hour notice rule applies to client emails, so it isn't checked here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import tools


@dataclass
class Check:
    errors: list[str] = field(default_factory=list)     # block saving
    warnings: list[str] = field(default_factory=list)   # allow "Save anyway"

    @property
    def ok(self) -> bool:
        return not self.errors


def client_name(client_id: str) -> str:
    client = tools.client_by_id(client_id)
    return client["name"] if client else client_id


def _pretty(reason: str) -> str:
    for gym in tools.GYM_INFO["gyms"]:
        reason = reason.replace(f" {gym}", f" {gym.title()}")
    return reason


def check_slot(start: datetime, gym: str, ignore_session_id: str | None = None) -> Check:
    """Check a manual booking against the live calendar."""
    result = Check(warnings=tools.hours_problems(start))
    for c in tools.find_conflicts(tools.load_sessions(), start, gym, ignore_session_id):
        result.errors.append(
            f"{tools.nice_time(tools.parse_time(c['start']))}, {client_name(c['client_id'])} "
            f"at {c['gym'].title()}: {_pretty(c['reason'])}.")
    return result


def _stamp(session: dict, action: str) -> None:
    session["updated"] = {"by": "manual", "action": action,
                          "at": datetime.now().isoformat(timespec="seconds")}


def _save_with(mutate) -> dict:
    calendar = tools.read_calendar()
    session = mutate(calendar["sessions"])
    tools.write_calendar(calendar)
    return session


def _find(sessions: list[dict], session_id: str) -> dict:
    for s in sessions:
        if s["id"] == session_id:
            return s
    raise ValueError(f"Session {session_id} isn't on the calendar any more.")


def create_session(client_id: str, gym: str, start: datetime, focus: str) -> dict:
    if not tools.client_by_id(client_id):
        raise ValueError(f"No client with id {client_id}")
    check = check_slot(start, gym)
    if not check.ok:
        raise ValueError(" ".join(check.errors))

    def mutate(sessions):
        session = {"id": tools.next_session_id(sessions), "client_id": client_id, "gym": gym,
                   "start": tools.fmt_time(start), "status": "booked", "focus": focus.strip()}
        _stamp(session, "add")
        sessions.append(session)
        return session
    return _save_with(mutate)


def update_session(session_id: str, client_id: str, gym: str, start: datetime, focus: str) -> dict:
    """Edit or reschedule a session (any of client, gym, time, focus)."""
    check = check_slot(start, gym, ignore_session_id=session_id)
    if not check.ok:
        raise ValueError(" ".join(check.errors))

    def mutate(sessions):
        session = _find(sessions, session_id)
        moved = session["start"] != tools.fmt_time(start) or session["gym"] != gym
        session.update(client_id=client_id, gym=gym, start=tools.fmt_time(start), focus=focus.strip())
        _stamp(session, "move" if moved else "edit")
        return session
    return _save_with(mutate)


def cancel_session(session_id: str) -> dict:
    def mutate(sessions):
        session = _find(sessions, session_id)
        session["status"] = "cancelled"
        _stamp(session, "cancel")
        return session
    return _save_with(mutate)


def restore_session(session_id: str) -> dict:
    """Book a cancelled session again, if its slot is still free."""
    session = _find(tools.load_sessions(), session_id)
    check = check_slot(tools.parse_time(session["start"]), session["gym"], ignore_session_id=session_id)
    if not check.ok:
        raise ValueError(" ".join(check.errors))

    def mutate(sessions):
        s = _find(sessions, session_id)
        s["status"] = "booked"
        _stamp(s, "restore")
        return s
    return _save_with(mutate)
