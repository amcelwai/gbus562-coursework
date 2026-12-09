"""Email in and out: the only module that reads the inbox or "sends" replies.

Today the inbox is the folder data/inbox/ (one .txt file per email) and
sending only saves the reply to the Sent folder (data/sent.json). To connect
Gmail later, change only this file: keep the function names and return shapes.

Email file format (same as the sample emails):
    From: Name <name@example.com>
    Sent: Wednesday, December 2, 2026 10:00 AM
    Subject: ...
    <blank line>
    body
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
INBOX_DIR = HERE / "data" / "inbox"
SENT_FILE = HERE / "data" / "sent.json"
SIMULATED_FILE = HERE / "data" / "simulated.json"   # names of emails made with the Simulate form
SENT_FORMAT = "%A, %B %-d, %Y %-I:%M %p"     # Wednesday, December 2, 2026 10:00 AM
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


@dataclass(frozen=True)
class Email:
    id: str             # file name, e.g. "03-ethan-slot-taken.txt"
    text: str           # the raw email exactly as received (this is what gets drafted and logged)
    from_name: str
    from_email: str
    sent_raw: str       # the Sent: line as written
    subject: str
    body: str


def _header(text: str, name: str) -> str:
    match = re.search(rf"^\s*{name}:\s*(.+?)\s*$", text, re.IGNORECASE | re.MULTILINE)
    return match.group(1) if match else ""


def _parse(email_id: str, text: str) -> Email:
    sender = _header(text, "From")
    address = EMAIL_RE.search(sender)
    name = re.sub(r"\s*<[^>]*>\s*", "", sender).strip() or (address.group(0) if address else sender)
    head, _, body = text.partition("\n\n")
    return Email(id=email_id, text=text, from_name=name, from_email=address.group(0) if address else "",
                 sent_raw=_header(text, "Sent") or _header(text, "Date"),
                 subject=_header(text, "Subject") or "(no subject)", body=body.strip())


def list_inbox() -> list[Email]:
    """Every email in the inbox, in file-name order."""
    return [_parse(p.name, p.read_text(encoding="utf-8")) for p in sorted(INBOX_DIR.glob("*.txt"))]


def get_email(email_id: str) -> Email:
    path = INBOX_DIR / Path(email_id).name
    if not path.is_file():
        raise FileNotFoundError(f"No email {email_id} in the inbox.")
    return _parse(path.name, path.read_text(encoding="utf-8"))


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40].strip("-") or "email"


def save_incoming(from_name: str, from_email: str, sent: datetime, subject: str, body: str) -> Email:
    """Save a simulated incoming email to the inbox, in the same format as the samples."""
    from_name, from_email, subject, body = (from_name.strip(), from_email.strip(),
                                            subject.strip(), body.strip())
    if not EMAIL_RE.fullmatch(from_email):
        raise ValueError("Enter a valid From email address.")
    if not from_name:
        raise ValueError("Enter the sender's name.")
    if not subject or not body:
        raise ValueError("Enter a subject and a message.")
    numbers = [int(m.group(1)) for p in INBOX_DIR.glob("*.txt") if (m := re.match(r"(\d+)-", p.name))]
    number = max(numbers, default=0) + 1
    name = f"{number:02d}-{_slug(from_name.split()[0])}-{_slug(subject)}.txt"
    text = (f"From: {from_name} <{from_email}>\nSent: {sent.strftime(SENT_FORMAT)}\n"
            f"Subject: {subject}\n\n{body}\n")
    (INBOX_DIR / name).write_text(text, encoding="utf-8")
    SIMULATED_FILE.write_text(json.dumps(sorted(set(simulated_ids()) | {name}), indent=2), encoding="utf-8")
    return _parse(name, text)


def simulated_ids() -> list[str]:
    """Inbox emails that were made with the Simulate form (not real or sample emails)."""
    if not SIMULATED_FILE.exists():
        return []
    return json.loads(SIMULATED_FILE.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ sending

def _write_sent(items: list[dict]) -> None:
    fd, tmp = tempfile.mkstemp(dir=SENT_FILE.parent, prefix=".sent-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2, ensure_ascii=False)
    os.replace(tmp, SENT_FILE)


def list_sent() -> list[dict]:
    """Sent replies, newest first."""
    if not SENT_FILE.exists():
        return []
    return sorted(json.loads(SENT_FILE.read_text(encoding="utf-8")), key=lambda m: m["sent_at"], reverse=True)


def send_reply(original: Email, body: str, sessions: list[dict]) -> dict:
    """'Send' a reply: for now, save it to the Sent folder. sessions links calendar changes."""
    items = list_sent()
    numbers = [int(m["id"][1:]) for m in items if re.fullmatch(r"M\d+", m["id"])]
    subject = original.subject if original.subject.lower().startswith("re:") else f"Re: {original.subject}"
    message = {
        "id": f"M{max(numbers, default=0) + 1:03d}",
        "to": f"{original.from_name} <{original.from_email}>",
        "subject": subject,
        "body": body,
        "sent_at": datetime.now().isoformat(timespec="seconds"),
        "in_reply_to": original.id,
        "sessions": sessions,
    }
    _write_sent(items + [message])
    return message


def clear_sent() -> None:
    if SENT_FILE.exists():
        SENT_FILE.unlink()
