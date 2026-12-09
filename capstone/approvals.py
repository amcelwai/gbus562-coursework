"""Approval workflow: draft an email, then approve, edit-and-send or reject it.

Statuses live in data/approvals.json (local state, cleared by Reset):
    new          not drafted yet (no record, or the last draft failed)
    pending      drafted, waiting for Andrew (includes guardrail-blocked drafts)
    approved     Approve & send: calendar change saved, reply in Sent
    edited_sent  Edit then send: as above, with Andrew's edits
    rejected     nothing saved or sent
    not_booking  flagged, no draft: Andrew handles it himself

Only draft() calls Claude (and so writes runs/log.jsonl). Approve, Reject and
Reset never call Claude and never touch the logs.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import email_service
import settings
import tools

APPROVALS_FILE = tools.DATA_DIR / "approvals.json"

STATUS_LABELS = {
    "new": "New",
    "pending": "Pending approval",
    "approved": "Approved",
    "edited_sent": "Edited & sent",
    "rejected": "Rejected",
    "not_booking": "Not a booking",
}


# ------------------------------------------------------------------ storage

def load() -> dict[str, dict]:
    if not APPROVALS_FILE.exists():
        return {}
    return json.loads(APPROVALS_FILE.read_text(encoding="utf-8"))


def _save(records: dict[str, dict]) -> None:
    fd, tmp = tempfile.mkstemp(dir=APPROVALS_FILE.parent, prefix=".approvals-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)
    os.replace(tmp, APPROVALS_FILE)


def _update(email_id: str, **fields) -> dict:
    records = load()
    record = records.get(email_id, {})
    record.update(fields, updated_at=datetime.now().isoformat(timespec="seconds"))
    records[email_id] = record
    _save(records)
    return record


def status_of(record: dict | None) -> str:
    return (record or {}).get("status", "new")


def pending_count() -> int:
    return sum(status_of(r) == "pending" for r in load().values())


# ------------------------------------------------------------------ drafting (calls Claude)

def trigger_for(email: email_service.Email, batch: bool = False) -> str:
    """What started a draft, as recorded in runs/calls.jsonl."""
    if email.id in email_service.simulated_ids():
        return f"Simulated email: {email.id}"
    return f"{'Draft all new' if batch else 'Draft'}: {email.id}"


def draft(email: email_service.Email, batch: bool = False) -> dict:
    """Draft one email with Claude. Writes one run-log line. Never saves a calendar change."""
    from agent import handle_email   # imported here so pages that never draft don't load the SDK

    try:
        result = handle_email(email.text, model=settings.model(), trigger=trigger_for(email, batch))
    except ValueError as exc:         # bad Sent: line, caught before any Claude call
        return _update(email.id, status="new", last_error=str(exc), error_kind="email")
    except RuntimeError as exc:       # e.g. no API key found, before any Claude call
        return _update(email.id, status="new", last_error=str(exc), error_kind="setup")
    if result["error"]:
        return _update(email.id, status="new", last_error=result["error"], error_kind="claude",
                       last_result=result)

    d = result["draft"]
    status = "not_booking" if d["category"] == "not_booking" else "pending"
    return _update(
        email.id, status=status, result=result, reply=d.get("reply", ""),
        changes=d.get("changes", []), reason=d.get("note_for_andrew", "") if status == "not_booking" else "",
        blocked=d["category"] == "blocked", drafted_at=datetime.now().isoformat(timespec="seconds"),
        last_error=None, error_kind=None)


# ------------------------------------------------------------------ approving (no Claude)

@dataclass
class Recheck:
    errors: list[str] = field(default_factory=list)     # block sending
    warnings: list[str] = field(default_factory=list)   # need a confirm

    @property
    def ok(self) -> bool:
        return not self.errors


def recheck(record: dict, changes: list[dict]) -> Recheck:
    """Check the calendar again right now (it may have changed since the draft).

    Time rules still use the email's Sent time, never the computer clock.
    Clashes and missing sessions block; hours and notice problems (only possible
    after an edit) are warnings Andrew can confirm.
    """
    out = Recheck()
    as_of = tools.parse_time(record["result"]["as_of"])
    ctx = tools.Context(as_of=as_of)
    live = {s["id"]: s for s in tools.load_sessions()}

    for ch in changes:
        who = ch["client_name"]
        if ch["action"] in ("move", "cancel"):
            s = live.get(ch["session_id"])
            if not s or s["status"] == "cancelled":
                out.errors.append(f"{who}'s session on {tools.nice_time(tools.parse_time(ch['old_start']))} "
                                  "is no longer on the calendar.")
                continue
            if s["start"] != ch["old_start"] or s["gym"] != ch["old_gym"]:
                out.errors.append(f"{who}'s session has changed since the draft "
                                  f"(now {tools.nice_time(tools.parse_time(s['start']))} at {s['gym'].title()}).")
                continue
        if ch["action"] in ("add", "move"):
            begin = tools.parse_time(ch["start"])
            for c in tools.find_conflicts(ctx.sessions(), begin, ch["gym"], ch.get("session_id")):
                other = tools.client_by_id(c["client_id"])
                out.errors.append(
                    f"{who}, {tools.nice_time(begin)} at {ch['gym'].title()} clashes with "
                    f"{other['name'] if other else c['client_id']} at {c['gym'].title()}, "
                    f"{tools.nice_time(tools.parse_time(c['start']))}: {c['reason']}.")
            for problem in tools.hours_problems(begin):
                out.warnings.append(f"{who}, {tools.nice_time(begin)}: {problem}")
            earliest = as_of + timedelta(hours=tools.RULES["booking_notice_hours"])
            if begin < earliest:
                out.warnings.append(f"{who}, {tools.nice_time(begin)}: less than "
                                    f"{tools.RULES['booking_notice_hours']} hours after the email was sent.")
        ctx.proposals.append(ch)      # two changes in one email can't clash with each other
    return out


def approve(email_id: str, reply: str, changes: list[dict], edited: bool, confirm_warnings: bool = False) -> dict:
    """Save the calendar changes, then 'send' the reply. Re-checks availability first."""
    record = load().get(email_id)
    if status_of(record) != "pending":
        raise ValueError("This email isn't waiting for approval.")
    if not reply.strip():
        raise ValueError("The reply is empty.")
    check = recheck(record, changes)
    if not check.ok:
        raise ValueError(" ".join(check.errors))
    if check.warnings and not confirm_warnings:
        raise ValueError("Confirm the warnings first: " + " ".join(check.warnings))

    saved = [tools.apply_change(ch) for ch in changes]
    links = [{"session_id": s["new_session_id"] if s["action"] == "add" else s["session_id"],
              "action": s["action"], "start": s["start"], "gym": s["gym"], "client_name": s["client_name"]}
             for s in saved]
    message = email_service.send_reply(email_service.get_email(email_id), reply.strip(), links)
    edited = edited or reply.strip() != (record.get("reply") or "").strip()
    return _update(email_id, status="edited_sent" if edited else "approved", sent_id=message["id"],
                   final_reply=reply.strip(), applied=saved, sessions=links, approved_at=message["sent_at"])


def reject(email_id: str) -> dict:
    if status_of(load().get(email_id)) != "pending":
        raise ValueError("This email isn't waiting for approval.")
    return _update(email_id, status="rejected", rejected_at=datetime.now().isoformat(timespec="seconds"))


# ------------------------------------------------------------------ reset

def reset_test_data() -> None:
    """Restore the calendar and clear approval statuses and the Sent folder.
    The run logs (runs/log.jsonl, runs/calls.jsonl) are never touched."""
    tools.reset_calendar()
    if APPROVALS_FILE.exists():
        APPROVALS_FILE.unlink()
    email_service.clear_sent()
