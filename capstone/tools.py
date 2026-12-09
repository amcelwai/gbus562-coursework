"""Calendar and client tools for the Trainer Booking Assistant.

Plain Python over the JSON files in data/. Claude calls these through agent.py.
All time rules are judged against `as_of` (the email's Sent: time), never the
computer clock, so a run can be repeated exactly.

Times are naive local Arlington, VA times written as "YYYY-MM-DDTHH:MM".
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE / "data"
CALENDAR_FILE = DATA_DIR / "calendar.json"              # the live calendar (approvals and manual edits)
ORIGINAL_FILE = DATA_DIR / "calendar_original.json"     # the fixed starting calendar; Reset copies it back

TIME_FMT = "%Y-%m-%dT%H:%M"


# ---------------------------------------------------------------- loading

def _load(name: str):
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


GYM_INFO = _load("gyms.json")
CLIENTS = _load("clients.json")
SESSION_MINUTES = GYM_INFO["session_minutes"]
SESSION_PRICE = GYM_INFO["session_price"]
RULES = GYM_INFO["rules"]


def parse_time(value: str) -> datetime:
    """Parse "2026-12-10T17:00" (also accepts a space or seconds)."""
    value = value.strip().replace(" ", "T")
    for fmt in (TIME_FMT, "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            pass
    raise ValueError(f"Could not read the time {value!r}; use YYYY-MM-DDTHH:MM")


def fmt_time(dt: datetime) -> str:
    return dt.strftime(TIME_FMT)


def nice_time(dt: datetime) -> str:
    """e.g. 'Thursday, Dec 10, 5:00 PM'."""
    return dt.strftime("%A, %b %-d, %-I:%M %p")


def read_calendar(live: bool = True) -> dict:
    """The live calendar (calendar.json) or, with live=False, the fixed original."""
    if live and not CALENDAR_FILE.exists():
        reset_calendar()
    return json.loads((CALENDAR_FILE if live else ORIGINAL_FILE).read_text(encoding="utf-8"))


def write_calendar(calendar: dict) -> None:
    """Save the live calendar in one step (write a temp file, then rename it)."""
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".calendar-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(calendar, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, CALENDAR_FILE)


def reset_calendar() -> None:
    """Put the live calendar back to calendar_original.json, byte for byte."""
    shutil.copyfile(ORIGINAL_FILE, CALENDAR_FILE)


def load_sessions(include_approved: bool = True) -> list[dict]:
    """Sessions from the live calendar (approved and manual changes included).
    include_approved=False reads calendar_original.json instead, so evaluate.py
    runs against the same calendar every time."""
    return [dict(s) for s in read_calendar(live=include_approved)["sessions"]]


def next_session_id(sessions: list[dict]) -> str:
    numbers = [int(s["id"][1:]) for s in sessions if re.fullmatch(r"S\d+", s["id"])]
    return f"S{max(numbers, default=0) + 1:03d}"


def _apply_to_list(sessions: list[dict], change: dict) -> None:
    action = change["action"]
    if action == "add":
        sessions.append({
            "id": change.get("new_session_id") or f"A-{change['change_id']}",
            "client_id": change["client_id"],
            "gym": change["gym"],
            "start": change["start"],
            "status": "booked",
            "focus": change.get("focus", ""),
        })
        return
    for s in sessions:
        if s["id"] == change["session_id"]:
            if action == "cancel":
                s["status"] = "cancelled"
            elif action == "move":
                s["start"] = change["start"]
                s["gym"] = change["gym"]
                if change.get("focus"):
                    s["focus"] = change["focus"]
            return


def client_by_id(client_id: str) -> dict | None:
    return next((c for c in CLIENTS if c["id"] == client_id), None)


def buffer_minutes(gym_a: str, gym_b: str) -> int:
    if gym_a == gym_b:
        return 0
    table = GYM_INFO["travel_buffer_minutes"]
    return table.get(f"{gym_a}|{gym_b}", table.get(f"{gym_b}|{gym_a}", 60))


# ---------------------------------------------------------------- context

@dataclass
class Context:
    """Everything one request's tools share: the clock, the calendar, the drafts."""
    as_of: datetime
    include_approved: bool = True
    proposals: list[dict] = field(default_factory=list)
    sender_email: str | None = None     # the email's From address; only this client's calendar can change

    def sessions(self) -> list[dict]:
        """The calendar plus changes already proposed in this run (so two
        requests in one email can't collide with each other)."""
        sessions = load_sessions(self.include_approved)
        for change in self.proposals:
            _apply_to_list(sessions, change)
        return sessions


# ---------------------------------------------------------------- tools

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def email_address(text: str | None) -> str | None:
    """The bare address from 'Name <a@b.com>' or 'a@b.com', lower-cased (None if there isn't one)."""
    found = EMAIL_RE.search(text or "")
    return found.group(0).lower() if found else None


def client_by_email(address: str | None) -> dict | None:
    """The client whose address on file is exactly this one. The only way to count as a known client."""
    address = email_address(address)
    return next((c for c in CLIENTS if c["email"].lower() == address), None) if address else None


def possible_clients(text: str) -> list[dict]:
    """Clients whose name matches words in `text` (a name, or an address like maya.t@x.com).
    A hint for Andrew only: a name match never makes someone a known client."""
    query = text.strip().lower()
    if not query:
        return []
    matches = [c for c in CLIENTS if query in c["name"].lower()]
    if not matches:
        local = query.split("@")[0] if "@" in query and " " not in query else query
        words = [w for w in re.split(r"[^a-z]+", local) if len(w) > 2]
        matches = [c for c in CLIENTS if any(w in c["name"].lower().split() for w in words)]
    return matches


def find_client(ctx: Context, name_or_email: str) -> dict:
    """Only an exact match on the email address counts as an existing client.
    Name matches come back separately as possible_matches for Andrew to check."""
    client = client_by_email(name_or_email)
    if client:
        return {"matches": [client], "possible_matches": [], "note": ""}
    possible = [{"id": c["id"], "name": c["name"], "email_on_file": c["email"]}
                for c in possible_clients(name_or_email)]
    if possible:
        names = ", ".join(f"{c['name']} ({c['email_on_file']})" for c in possible)
        note = (f"No client has this email address, so this is NOT a known client. Possible match by name: "
                f"{names}. Unverified: don't propose any change; submit not_booking and name the possible "
                "match in the note so Andrew can check.")
    else:
        note = "No existing client matches. This may be a new person."
    return {"matches": [], "possible_matches": possible, "note": note}


def get_recent_sessions(ctx: Context, client_id: str, n: int = 3) -> dict:
    if not client_by_id(client_id):
        raise ValueError(f"No client with id {client_id}")
    mine = sorted((s for s in ctx.sessions() if s["client_id"] == client_id), key=lambda s: s["start"])
    past = [s for s in mine if parse_time(s["start"]) < ctx.as_of and s["status"] != "cancelled"]
    upcoming = [s for s in mine if parse_time(s["start"]) >= ctx.as_of and s["status"] != "cancelled"]

    def view(s):
        return {"session_id": s["id"], "gym": s["gym"], "start": s["start"],
                "when": nice_time(parse_time(s["start"])), "focus": s.get("focus", "")}

    return {"recent": [view(s) for s in past[-max(1, n):]], "upcoming": [view(s) for s in upcoming]}


def hours_problems(begin: datetime) -> list[str]:
    """Working-hours rules: Monday off, open to last start, :00 or :30 starts."""
    problems = []
    day = begin.strftime("%A")
    hours = GYM_INFO["hours"][day]
    if hours is None:
        problems.append(f"{day} is Andrew's day off.")
    else:
        opening = datetime.combine(begin.date(), datetime.strptime(hours["open"], "%H:%M").time())
        last = datetime.combine(begin.date(), datetime.strptime(hours["last_start"], "%H:%M").time())
        if not opening <= begin <= last:
            problems.append(f"Outside hours: on {day}s sessions start between "
                            f"{opening.strftime('%-I:%M %p')} and {last.strftime('%-I:%M %p')}.")
    if begin.minute not in RULES["start_minutes_allowed"]:
        problems.append("Sessions start on the hour or half hour.")
    return problems


def find_conflicts(sessions: list[dict], begin: datetime, gym: str,
                   ignore_session_id: str | None = None) -> list[dict]:
    """Sessions that overlap begin, or leave too little travel time between gyms."""
    end = begin + timedelta(minutes=SESSION_MINUTES)
    conflicts = []
    for s in sessions:
        if s["status"] == "cancelled" or s["id"] == ignore_session_id:
            continue
        o_begin = parse_time(s["start"])
        o_end = o_begin + timedelta(minutes=SESSION_MINUTES)
        buf = timedelta(minutes=buffer_minutes(gym, s["gym"]))
        if begin < o_end + buf and o_begin < end + buf:
            if begin < o_end and o_begin < end:
                why = "time already booked"
            else:
                why = f"needs a {int(buf.total_seconds() // 60)}-minute travel buffer between {s['gym']} and {gym}"
            conflicts.append({"id": s["id"], "client_id": s["client_id"], "start": s["start"],
                              "gym": s["gym"], "reason": why})
    return conflicts


def check_availability(ctx: Context, start: str, gym: str, ignore_session_id: str | None = None) -> dict:
    """Apply hours, start-minute, 12-hour notice and gym travel buffers."""
    if gym not in GYM_INFO["gyms"]:
        raise ValueError(f"Unknown gym {gym!r}; use one of {list(GYM_INFO['gyms'])}")
    begin = parse_time(start)
    reasons = hours_problems(begin)

    earliest = ctx.as_of + timedelta(hours=RULES["booking_notice_hours"])
    if begin < earliest:
        reasons.append(f"Less than {RULES['booking_notice_hours']} hours' notice "
                       f"(earliest allowed start is {nice_time(earliest)}).")

    conflicts = find_conflicts(ctx.sessions(), begin, gym, ignore_session_id)
    if conflicts:
        reasons.append("Clashes with another session: " + "; ".join(
            f"{nice_time(parse_time(c['start']))} at {c['gym']} ({c['reason']})" for c in conflicts))

    return {"start": fmt_time(begin), "when": nice_time(begin), "gym": gym,
            "available": not reasons, "reasons": reasons}


def find_open_slots(ctx: Context, gym: str, near_datetime: str, count: int = 3) -> dict:
    """Open start times at `gym` closest to `near_datetime` (searches +/- 7 days)."""
    near = parse_time(near_datetime)
    count = max(1, min(int(count), 6))
    t = (near - timedelta(days=7)).replace(minute=0)
    stop = near + timedelta(days=7)
    found = []
    while t <= stop:
        if check_availability(ctx, fmt_time(t), gym)["available"]:
            found.append(t)
        t += timedelta(minutes=30)
    found.sort(key=lambda x: (abs((x - near).total_seconds()), x))
    best = sorted(found[:count])
    return {"gym": gym, "near": fmt_time(near),
            "open_slots": [{"start": fmt_time(x), "when": nice_time(x)} for x in best]}


def propose_change(ctx: Context, action: str, client_id: str, session_id: str | None = None,
                   gym: str | None = None, start: str | None = None, focus: str | None = None) -> dict:
    """Validate one calendar change and hold it for Andrew's approval. Never saves."""
    client = client_by_id(client_id)
    if not client:
        raise ValueError(f"No client with id {client_id}")
    # Enforced in code, not just the prompt: only the client's own address can change their calendar.
    sender = email_address(ctx.sender_email)
    if sender != client["email"].lower():
        raise ValueError(
            f"Refused: the email was sent from {sender or 'an unknown address'}, which isn't "
            f"{client['name']}'s address on file. No change can be made for {client['name']} from this "
            "email. Submit not_booking and tell Andrew who it might be.")
    change = {"change_id": f"chg-{len(ctx.proposals) + 1}", "action": action,
              "client_id": client_id, "client_name": client["name"], "fee": 0, "fee_reason": ""}

    if action == "add":
        if not gym or not start:
            raise ValueError("add needs gym and start")
        check = check_availability(ctx, start, gym)
        if not check["available"]:
            raise ValueError("That slot can't be booked: " + " ".join(check["reasons"]))
        change.update(gym=gym, start=check["start"], focus=focus or "",
                      fee_reason=f"New session, ${SESSION_PRICE}.")

    elif action in ("move", "cancel"):
        session = next((s for s in ctx.sessions() if s["id"] == session_id), None)
        if not session or session["client_id"] != client_id:
            raise ValueError(f"Session {session_id} isn't a session for {client['name']}")
        if session["status"] == "cancelled":
            raise ValueError(f"Session {session_id} is already cancelled")
        old_start = parse_time(session["start"])
        if old_start <= ctx.as_of:
            raise ValueError(f"Session {session_id} has already started or passed")
        notice = (old_start - ctx.as_of).total_seconds() / 3600
        change.update(session_id=session_id, old_start=session["start"], old_gym=session["gym"],
                      hours_notice=round(notice, 1))
        if action == "cancel":
            late = notice < RULES["cancel_free_hours"]
            change.update(gym=session["gym"], start=session["start"], focus="",
                          fee=RULES["cancel_late_fee"] if late else 0,
                          fee_reason=(f"Late cancellation ({notice:.1f}h notice, under 24h): 50% fee, ${RULES['cancel_late_fee']}."
                                      if late else f"Cancelled with {notice:.1f}h notice: full refund, no fee."))
        else:
            if not start:
                raise ValueError("move needs the new start")
            new_gym = gym or session["gym"]
            check = check_availability(ctx, start, new_gym, ignore_session_id=session_id)
            if not check["available"]:
                raise ValueError("The new time can't be booked: " + " ".join(check["reasons"]))
            late = notice < RULES["reschedule_free_hours"]
            change.update(gym=new_gym, start=check["start"], focus=focus or session.get("focus", ""),
                          fee=RULES["reschedule_late_fee"] if late else 0,
                          fee_reason=(f"Late reschedule ({notice:.1f}h notice, under 24h): 25% fee, ${RULES['reschedule_late_fee']}."
                                      if late else f"Rescheduled with {notice:.1f}h notice: no fee."))
    else:
        raise ValueError("action must be add, move, or cancel")

    change["when"] = nice_time(parse_time(change["start"]))
    change["gym_name"] = GYM_INFO["gyms"][change["gym"]]["name"]
    ctx.proposals.append(change)
    return change


def apply_change(change: dict) -> dict:
    """Save one approved change to the live calendar. Called only by Approve, never by Claude."""
    calendar = read_calendar()
    sessions = calendar["sessions"]
    saved = dict(change)
    saved["approved_at"] = datetime.now().isoformat(timespec="seconds")
    if saved["action"] == "add":
        saved["new_session_id"] = next_session_id(sessions)
    elif not any(s["id"] == saved.get("session_id") for s in sessions):
        raise ValueError(f"Session {saved.get('session_id')} is no longer on the calendar.")
    _apply_to_list(sessions, saved)
    target = saved["new_session_id"] if saved["action"] == "add" else saved["session_id"]
    for s in sessions:
        if s["id"] == target:
            s["updated"] = {"by": "approval", "action": saved["action"], "at": saved["approved_at"]}
    write_calendar(calendar)
    return saved


# ---------------------------------------------------------------- tool specs for Claude

TOOL_FUNCTIONS = {
    "find_client": find_client,
    "get_recent_sessions": get_recent_sessions,
    "check_availability": check_availability,
    "find_open_slots": find_open_slots,
    "propose_change": propose_change,
}

GYM_ENUM = list(GYM_INFO["gyms"])

TOOL_SPECS = [
    {
        "name": "find_client",
        "description": "Look up a client by the sender's email address. Only an exact address match is an "
                       "existing client (returned in matches, with id, home gym, goals and notes including "
                       "injuries). A name-only match comes back in possible_matches: it is unverified, so treat "
                       "the sender as unknown and don't propose changes.",
        "input_schema": {"type": "object", "properties": {
            "name_or_email": {"type": "string", "description": "The sender's email address (best) or name."}},
            "required": ["name_or_email"]},
    },
    {
        "name": "get_recent_sessions",
        "description": "Get a client's last n past sessions (with the focus of each) and all of their upcoming "
                       "sessions (with session_id, needed to move or cancel one).",
        "input_schema": {"type": "object", "properties": {
            "client_id": {"type": "string"},
            "n": {"type": "integer", "description": "How many past sessions to return (2-3 is usual)."}},
            "required": ["client_id"]},
    },
    {
        "name": "check_availability",
        "description": "Check whether a 60-minute session can start at a time and gym. Applies opening hours "
                       "(Monday off), start on the hour or half hour, the 12-hour booking notice rule (judged "
                       "against the email's Sent time) and travel buffers between gyms. Returns available plus reasons.",
        "input_schema": {"type": "object", "properties": {
            "start": {"type": "string", "description": "Local start time, YYYY-MM-DDTHH:MM"},
            "gym": {"type": "string", "enum": GYM_ENUM},
            "ignore_session_id": {"type": "string", "description": "When checking a reschedule, the session being moved."}},
            "required": ["start", "gym"]},
    },
    {
        "name": "find_open_slots",
        "description": "Find open start times at a gym closest to a requested time (searches a week either way). "
                       "Every slot returned already passes check_availability. Use it to offer alternatives.",
        "input_schema": {"type": "object", "properties": {
            "gym": {"type": "string", "enum": GYM_ENUM},
            "near_datetime": {"type": "string", "description": "YYYY-MM-DDTHH:MM to search around"},
            "count": {"type": "integer", "description": "How many slots (2-3 usual)."}},
            "required": ["gym", "near_datetime"]},
    },
    {
        "name": "propose_change",
        "description": "Draft one calendar change for Andrew to approve (nothing is saved). action=add needs "
                       "client_id, gym, start, focus. action=move needs client_id, session_id, start (gym optional, "
                       "defaults to the same gym), focus. action=cancel needs client_id, session_id. Re-checks the "
                       "rules and works out any late fee from the Sent time. Refuses any change for a client "
                       "unless the email came from that client's address on file. Returns a change_id and the fee to "
                       "mention in the reply, or an error if the change breaks a rule.",
        "input_schema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["add", "move", "cancel"]},
            "client_id": {"type": "string"},
            "session_id": {"type": "string"},
            "gym": {"type": "string", "enum": GYM_ENUM},
            "start": {"type": "string", "description": "YYYY-MM-DDTHH:MM (new time for add/move)"},
            "focus": {"type": "string", "description": "Suggested session focus, short (e.g. 'Upper body + core')."}},
            "required": ["action", "client_id"]},
    },
    {
        "name": "submit_draft",
        "description": "Finish: submit the reply draft and the change_ids to show Andrew. Call this exactly once, "
                       "last. Any booking, reschedule or cancellation request is category=booking with a "
                       "reply, even with no change_ids (e.g. the time is taken and the reply offers others). "
                       "Only emails that aren't such requests use category=not_booking with an empty reply.",
        "input_schema": {"type": "object", "properties": {
            "category": {"type": "string", "enum": ["booking", "not_booking"]},
            "reply": {"type": "string", "description": "The full email reply to the client, ending with the sign-off."},
            "change_ids": {"type": "array", "items": {"type": "string"},
                           "description": "change_ids from propose_change to include (empty if none)."},
            "note_for_andrew": {"type": "string", "description": "One short line for Andrew (what you did or why it's flagged)."}},
            "required": ["category", "reply", "change_ids", "note_for_andrew"]},
    },
]
