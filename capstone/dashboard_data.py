"""Numbers for the Dashboard, worked out from the app's own files.

Everything here is read from data/ (calendar, clients, gyms, approvals, Sent)
and runs/calls.jsonl. Nothing is hard-coded or estimated. The page
(app_pages/dashboard.py) only draws what these functions return.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import activity
import approvals
import email_service
import tools

PERIODS = {"This week": "week", "This month": "month"}
CHECK_IN_DAYS = 14          # a client with no session for this long and nothing booked


# ------------------------------------------------------------------ periods

@dataclass
class Period:
    start: date            # first day (inclusive)
    end: date              # day after the last day (exclusive)
    label: str             # "this week"
    prev_label: str        # "last week"

    def has(self, d: date) -> bool:
        return self.start <= d < self.end

    @property
    def days(self) -> list[date]:
        return [self.start + timedelta(days=i) for i in range((self.end - self.start).days)]


def period(kind: str, today: date) -> tuple[Period, Period]:
    """The current period and the one before it."""
    if kind == "week":
        start = today - timedelta(days=today.weekday())
        cur = Period(start, start + timedelta(days=7), "this week", "last week")
        prev = Period(start - timedelta(days=7), start, "last week", "the week before")
    else:
        start = today.replace(day=1)
        nxt = (start + timedelta(days=32)).replace(day=1)
        prev_start = (start - timedelta(days=1)).replace(day=1)
        cur = Period(start, nxt, "this month", "last month")
        prev = Period(prev_start, start, "last month", "the month before")
    return cur, prev


def day_of(s: dict) -> date:
    return tools.parse_time(s["start"]).date()


def booked(sessions: list[dict]) -> list[dict]:
    return [s for s in sessions if s["status"] != "cancelled"]


def in_period(sessions: list[dict], p: Period) -> list[dict]:
    return [s for s in sessions if p.has(day_of(s))]


def gym_name(gym: str) -> str:
    return tools.GYM_INFO["gyms"][gym]["neighborhood"]


def client_name(client_id: str) -> str:
    c = tools.client_by_id(client_id)
    return c["name"] if c else client_id


# ------------------------------------------------------------------ business numbers

def open_hours(p: Period) -> float:
    """Hours the trainer can work in the period (gyms.json hours, Monday off)."""
    total = 0.0
    for d in p.days:
        hours = tools.GYM_INFO["hours"][f"{d:%A}"]
        if hours:
            o = datetime.strptime(hours["open"], "%H:%M")
            c = datetime.strptime(hours["close"], "%H:%M")
            total += (c - o).seconds / 3600
    return total


def late_fees(records: dict, p: Period) -> list[dict]:
    """Late cancel / reschedule fees from sent approvals, dated by the session they were charged for."""
    out = []
    for email_id, rec in records.items():
        if approvals.status_of(rec) not in ("approved", "edited_sent"):
            continue
        for ch in rec.get("applied") or rec.get("changes") or []:
            fee = ch.get("fee") or 0
            when = ch.get("old_start") or ch.get("start")
            if fee and when and p.has(tools.parse_time(when).date()):
                out.append({"email_id": email_id, "client_name": ch.get("client_name", ""),
                            "action": ch["action"], "fee": fee, "when": when})
    return out


@dataclass
class Business:
    sessions: int
    revenue: float
    fees: float
    booked_hours: float
    open_hours: float
    cancelled: int

    @property
    def utilization(self) -> float:
        return self.booked_hours / self.open_hours if self.open_hours else 0.0


def business(sessions: list[dict], records: dict, p: Period) -> Business:
    mine = in_period(sessions, p)
    live = booked(mine)
    fees = sum(f["fee"] for f in late_fees(records, p))
    return Business(
        sessions=len(live),
        revenue=len(live) * tools.SESSION_PRICE + fees,
        fees=fees,
        booked_hours=len(live) * tools.SESSION_MINUTES / 60,
        open_hours=open_hours(p),
        cancelled=len(mine) - len(live),
    )


def sessions_by_day(sessions: list[dict], p: Period) -> list[dict]:
    """Rows for the stacked bar chart: one per day, a column per gym."""
    counts = defaultdict(Counter)
    for s in booked(in_period(sessions, p)):
        counts[day_of(s)][s["gym"]] += 1
    rows = []
    for d in p.days:
        label = f"{d:%a %-d}" if (p.end - p.start).days <= 7 else f"{d:%-d}"
        rows.append({"Day": label, **{g: counts[d][g] for g in tools.GYM_INFO["gyms"]}})
    return rows


def gym_mix(sessions: list[dict], p: Period) -> dict[str, int]:
    c = Counter(s["gym"] for s in booked(in_period(sessions, p)))
    return {g: c[g] for g in tools.GYM_INFO["gyms"]}


def top_clients(sessions: list[dict], p: Period, n: int = 5) -> list[tuple[str, int]]:
    c = Counter(s["client_id"] for s in booked(in_period(sessions, p)))
    return [(client_name(cid), k) for cid, k in c.most_common(n)]


def check_ins(sessions: list[dict], today: date) -> list[dict]:
    """Clients with no session in CHECK_IN_DAYS and nothing booked ahead, longest gap first."""
    out = []
    for client in tools.CLIENTS:
        mine = booked([s for s in sessions if s["client_id"] == client["id"]])
        if any(day_of(s) >= today for s in mine):
            continue
        last = max((day_of(s) for s in mine), default=None)
        gap = (today - last).days if last else None
        if gap is None or gap >= CHECK_IN_DAYS:
            out.append({"client_id": client["id"], "name": client["name"], "last": last, "days": gap})
    return sorted(out, key=lambda r: -(r["days"] or 10_000))


# ------------------------------------------------------------------ today

def timeline(sessions: list[dict], today: date) -> list[dict]:
    """Today's sessions in order, each with the gap or travel before the next one."""
    todays = sorted(booked([s for s in sessions if day_of(s) == today]), key=lambda s: s["start"])
    out = []
    for i, s in enumerate(todays):
        item = {"session": s, "gap": None}
        if i + 1 < len(todays):
            nxt = todays[i + 1]
            end = tools.parse_time(s["start"]) + timedelta(minutes=tools.SESSION_MINUTES)
            free = int((tools.parse_time(nxt["start"]) - end).total_seconds() // 60)
            travel = tools.buffer_minutes(s["gym"], nxt["gym"]) if s["gym"] != nxt["gym"] else 0
            item["gap"] = {"free": free, "travel": travel, "to": nxt["gym"]}
        out.append(item)
    return out


# ------------------------------------------------------------------ needs attention

@dataclass
class Attention:
    kind: str          # blocked, failed, clash, unknown, customer, reply, hours, new
    severity: str      # error, suspect (may be posing as a client), person (someone waiting on you),
                       # warning, info
    title: str
    detail: str
    email_id: str | None = None
    session: dict | None = None


def attention(sessions: list[dict], records: dict, emails: list, now: datetime) -> list[Attention]:
    items: list[Attention] = []
    new_count = 0
    for e in emails:
        rec = records.get(e.id)
        status = approvals.status_of(rec)
        if status == "new":
            if rec and rec.get("last_error"):
                items.append(Attention("failed", "error", f"Draft failed: {approvals.display_name(e)}",
                                       e.subject, email_id=e.id))
            else:
                new_count += 1
        elif status == "not_booking" and not rec.get("handled_at"):
            reason = rec.get("reason") or e.subject
            kind, who = approvals.sender_kind(e)
            if kind == "unknown":
                names = " or ".join(c["name"] for c in who)
                items.append(Attention("unknown", "suspect", f"Unknown sender: might be {names}",
                                       reason if e.from_email.lower() in reason.lower() else
                                       f"From {e.from_email}, which isn't their address on file. {reason}",
                                       email_id=e.id))
            elif kind == "new":
                items.append(Attention("customer", "person", f"New customer: {approvals.display_name(e)}", reason,
                                       email_id=e.id))
            else:
                items.append(Attention("reply", "person", f"Needs your reply: {approvals.display_name(e)}", reason,
                                       email_id=e.id))
        elif status == "pending":
            if rec.get("blocked"):
                items.append(Attention("blocked", "error", f"Guardrail blocked: {approvals.display_name(e)}",
                                       "Write the reply yourself or reject it.", email_id=e.id))
                continue
            check = approvals.recheck(rec, rec.get("changes", []))
            if check.errors:
                items.append(Attention("clash", "error", f"Draft no longer fits: {approvals.display_name(e)}",
                                       check.errors[0], email_id=e.id))
    for s in sorted(booked(sessions), key=lambda s: s["start"]):
        start = tools.parse_time(s["start"])
        if start < now:
            continue
        problems = tools.hours_problems(start)
        if problems:
            items.append(Attention("hours", "warning", f"Outside hours: {client_name(s['client_id'])}",
                                   f"{tools.nice_time(start)}. {problems[0]}", session=s))
    if new_count:
        items.append(Attention("new", "info", f"{new_count} new email{'s' * (new_count != 1)} to draft",
                               "Drafting calls Claude for each one."))
    order = {"error": 0, "suspect": 1, "person": 2, "warning": 3, "info": 4}
    return sorted(items, key=lambda a: order[a.severity])


# ------------------------------------------------------------------ AI performance

OUTCOMES = {"approved": "Approved as-is", "edited_sent": "Edited, then sent", "rejected": "Rejected",
            "not_booking": "Not a booking", "pending": "Waiting"}


def draft_outcomes(records: dict, p: Period) -> dict[str, int]:
    c = Counter()
    for rec in records.values():
        drafted = rec.get("drafted_at")
        status = approvals.status_of(rec)
        if drafted and status in OUTCOMES and p.has(datetime.fromisoformat(drafted).date()):
            c[status] += 1
    return {k: c[k] for k in OUTCOMES}


@dataclass
class AIStats:
    cost: float
    calls: int
    drafts: int
    uncosted: int
    avg_cost: float | None
    avg_seconds: float | None
    errors: int

    @property
    def error_rate(self) -> float:
        return self.errors / self.calls if self.calls else 0.0


def ai_stats(calls: list[dict], prefs: dict, p: Period) -> AIStats:
    mine = [c for c in calls if p.has(c["local_time"].date())]
    t = activity.totals(mine, prefs)
    per_draft = defaultdict(float)
    for c in mine:
        per_draft[c["request_id"]] += c.get("latency_seconds") or 0
    return AIStats(
        cost=t.cost, calls=t.calls, drafts=t.drafts, uncosted=t.uncosted,
        avg_cost=t.cost / t.drafts if t.drafts and not t.uncosted else None,
        avg_seconds=sum(per_draft.values()) / len(per_draft) if per_draft else None,
        errors=sum(1 for c in mine if c.get("error")),
    )


def daily_spend(calls: list[dict], prefs: dict, today: date, days: int = 14) -> list[dict]:
    cost = defaultdict(float)
    for c in calls:
        cost[c["local_time"].date()] += activity.call_cost(c, prefs) or 0
    return [{"Day": f"{d:%b %-d}", "Spend ($)": round(cost[d], 4)}
            for d in (today - timedelta(days=i) for i in range(days - 1, -1, -1))]


# ------------------------------------------------------------------ recent activity

def recent_activity(sessions: list[dict], records: dict, emails: list, n: int = 6) -> list[dict]:
    """The latest things that happened, newest first: sent replies, drafts, rejections, manual edits."""
    names = {e.id: approvals.display_name(e) for e in emails}
    events = []
    for m in email_service.list_sent():
        events.append({"at": m["sent_at"], "icon": ":material/send:",
                       "text": f"Reply sent to {m['to'].split(' <')[0]}", "detail": m["subject"]})
    for eid, rec in records.items():
        who = names.get(eid, eid)
        if rec.get("drafted_at"):
            if approvals.status_of(rec) == "not_booking":
                events.append({"at": rec["drafted_at"], "icon": ":material/flag:",
                               "text": f"Flagged not a booking: {who}", "detail": rec.get("reason", "")})
            else:
                events.append({"at": rec["drafted_at"], "icon": ":material/auto_awesome:",
                               "text": f"Claude drafted a reply to {who}", "detail": ""})
        if rec.get("rejected_at"):
            events.append({"at": rec["rejected_at"], "icon": ":material/block:",
                           "text": f"Rejected draft for {who}", "detail": ""})
    verbs = {"add": "Added", "move": "Moved", "edit": "Edited", "cancel": "Cancelled", "restore": "Restored"}
    for s in sessions:
        u = s.get("updated") or {}
        if u.get("by") == "manual" and u.get("at"):
            events.append({"at": u["at"], "icon": ":material/edit_calendar:",
                           "text": f"{verbs.get(u.get('action'), 'Changed')} {client_name(s['client_id'])}'s "
                                   "session by hand",
                           "detail": tools.nice_time(tools.parse_time(s["start"]))})
    for e in events:
        e["when"] = datetime.fromisoformat(e["at"]).replace(tzinfo=None)
    return sorted(events, key=lambda e: e["when"], reverse=True)[:n]


def ago(when: datetime, now: datetime) -> str:
    secs = int((now - when).total_seconds())
    if secs < 60:
        return "just now"
    if secs < 3600:
        return f"{secs // 60}m ago"
    if secs < 86400:
        return f"{secs // 3600}h ago"
    days = secs // 86400
    return "yesterday" if days == 1 else f"{days}d ago" if days < 7 else f"{when:%b %-d}"
