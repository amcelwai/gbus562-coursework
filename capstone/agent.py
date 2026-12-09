"""Trainer Booking Assistant: the Claude agent loop.

handle_email(email_text) reads one client email, lets Claude call the tools in
tools.py, and returns a draft (reply + proposed calendar changes) for Andrew to
approve. Every call appends one line to runs/log.jsonl with the token and time
totals across all the Claude calls it made (exactly seven fields), and one line
per Claude API call to runs/calls.jsonl (full request and response, tokens,
latency, cost, and the log line it belongs to).

Usage (command line, prints the draft):
    .venv/bin/python capstone/agent.py capstone/data/inbox/01-maya-simple-booking.txt
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import anthropic

import guardrail
import settings
import tools
from prompts import SYSTEM_PROMPT, user_message

HERE = Path(__file__).resolve().parent
KEY_DIR = HERE.parent.parent          # the GBUS-562 folder, outside the repo
LOG_FILE = HERE / "runs" / "log.jsonl"
CALLS_FILE = HERE / "runs" / "calls.jsonl"

MODEL = "claude-sonnet-5"
MAX_TOKENS = 16000
MAX_TURNS = 15

SENT_FORMATS = [
    "%A, %B %d, %Y %I:%M %p",   # Wednesday, December 2, 2026 10:00 AM
    "%a, %b %d, %Y %I:%M %p",   # Wed, Dec 2, 2026 10:00 AM
    "%B %d, %Y %I:%M %p",       # December 2, 2026 10:00 AM
    "%Y-%m-%d %H:%M",           # 2026-12-02 10:00
    "%m/%d/%Y %I:%M %p",        # 12/02/2026 10:00 AM
]


def load_api_key() -> str:
    """Return the API key from the environment or API-Key.txt (never saved or printed)."""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key:
        return key
    for path in KEY_DIR.iterdir():   # match API-Key.txt / api-key.txt
        if path.is_file() and path.name.lower() == "api-key.txt":
            key = path.read_text(encoding="utf-8").strip()
            if key:
                return key
    raise RuntimeError(f"No API key found: set ANTHROPIC_API_KEY or put API-Key.txt in {KEY_DIR}")


def key_source() -> str | None:
    """Where the API key would come from, without reading it out (for the Settings page)."""
    if os.environ.get("ANTHROPIC_API_KEY", "").strip():
        return "the ANTHROPIC_API_KEY environment variable"
    for path in KEY_DIR.iterdir():
        if path.is_file() and path.name.lower() == "api-key.txt" and path.stat().st_size > 0:
            return f"{path.name} in the folder above the repo"
    return None


def parse_sent(email_text: str) -> datetime:
    """Read the email's Sent: line. All time rules use this, never the computer clock."""
    match = re.search(r"^\s*(?:Sent|Date):\s*(.+?)\s*$", email_text, re.IGNORECASE | re.MULTILINE)
    if not match:
        raise ValueError("The email needs a 'Sent:' line, e.g. 'Sent: Wednesday, December 2, 2026 10:00 AM'.")
    raw = re.sub(r"\s+", " ", match.group(1))
    for fmt in SENT_FORMATS:
        try:
            return datetime.strptime(raw, fmt)
        except ValueError:
            pass
    raise ValueError(f"Couldn't read the Sent time {raw!r}. Use e.g. 'Wednesday, December 2, 2026 10:00 AM'.")


def parse_from(email_text: str) -> tuple[str, str | None]:
    """The email's From: line as (display name, lower-cased address). Missing parts come back empty/None."""
    match = re.search(r"^\s*From:\s*(.+?)\s*$", email_text, re.IGNORECASE | re.MULTILINE)
    raw = match.group(1) if match else ""
    name = re.sub(r"<[^>]*>", "", raw).strip().strip('"') or ""
    return name, tools.email_address(raw)


def date_reference(as_of: datetime, days: int = 14) -> str:
    return "; ".join((as_of + timedelta(days=i)).strftime("%a %b %-d") +
                     (" (today)" if i == 0 else "") for i in range(days + 1))


def run_tool(ctx: tools.Context, name: str, args: dict) -> tuple[str, bool]:
    """Run one tool; return (JSON text, is_error)."""
    try:
        result = tools.TOOL_FUNCTIONS[name](ctx, **args)
        return json.dumps(result), False
    except KeyError:
        return json.dumps({"error": f"Unknown tool {name}"}), True
    except (ValueError, TypeError) as exc:
        return json.dumps({"error": str(exc)}), True


def _plain(value):
    """SDK objects -> plain JSON-ready data (for calls.jsonl)."""
    return json.loads(json.dumps(value, default=lambda o: o.to_dict() if hasattr(o, "to_dict") else str(o)))


def write_log(email_text: str, output: dict, model: str, in_tok: int, out_tok: int, seconds: float) -> tuple[int, str]:
    """Append one run-log line; return (its 1-based line number, its timestamp)."""
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    line_no = 1
    if LOG_FILE.exists():
        with LOG_FILE.open("rb") as f:
            line_no = sum(1 for _ in f) + 1
    line = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": model,
        "input": email_text,
        "output": output,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "seconds": round(seconds, 2),
    }
    with LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return line_no, line["timestamp"]


def write_calls(calls: list[dict], log_line: int, log_timestamp: str) -> None:
    """Append one calls.jsonl line per Claude API call, linked to its log.jsonl line."""
    if not calls:
        return
    with CALLS_FILE.open("a", encoding="utf-8") as f:
        for call in calls:
            call.update(log_line=log_line, log_timestamp=log_timestamp)
            f.write(json.dumps(call, ensure_ascii=False) + "\n")


def handle_email(email_text: str, include_approved: bool = True, model: str = MODEL,
                 client: anthropic.Anthropic | None = None, trigger: str = "CLI") -> dict:
    """Draft a reply and calendar changes for one email. Never saves a change.

    trigger says what started the draft (e.g. "Draft: 03-ethan-slot-taken.txt");
    it's recorded with each call in runs/calls.jsonl."""
    as_of = parse_sent(email_text)          # fails before any Claude call (so no log line)
    if client is None:
        client = anthropic.Anthropic(api_key=load_api_key())

    sender_name, sender_email = parse_from(email_text)
    ctx = tools.Context(as_of=as_of, include_approved=include_approved, sender_email=sender_email)
    sent_label = as_of.strftime("%A, %B %-d, %Y at %-I:%M %p")
    messages = [{"role": "user", "content": user_message(email_text, sent_label, date_reference(as_of))}]
    trace: list[dict] = []
    in_tok = out_tok = 0
    seconds = 0.0
    draft = None
    error = None
    request_id = f"draft-{uuid.uuid4().hex[:12]}"
    prices = settings.load()
    calls: list[dict] = []

    try:
        for turn in range(1, MAX_TURNS + 1):
            request = {"model": model, "max_tokens": MAX_TOKENS, "system": SYSTEM_PROMPT,
                       "tools": tools.TOOL_SPECS, "messages": _plain(messages)}
            call = {"timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                    "request_id": request_id, "turn": turn, "trigger": trigger, "model": model}
            calls.append(call)
            started = time.perf_counter()
            try:
                response = client.messages.create(**{**request, "messages": messages})
            except Exception as exc:
                call.update(input_tokens=0, output_tokens=0,
                            latency_seconds=round(time.perf_counter() - started, 3),
                            cost_usd=0.0, prices_per_mtok=settings.prices_for(model, prices),
                            stop_reason=None, api_request_id=getattr(exc, "request_id", None),
                            error=f"{type(exc).__name__}: {exc}", request=request, response=None)
                raise
            latency = time.perf_counter() - started
            seconds += latency
            in_tok += response.usage.input_tokens
            out_tok += response.usage.output_tokens
            call.update(input_tokens=response.usage.input_tokens, output_tokens=response.usage.output_tokens,
                        latency_seconds=round(latency, 3),
                        cost_usd=settings.cost(model, response.usage.input_tokens,
                                               response.usage.output_tokens, prices),
                        prices_per_mtok=settings.prices_for(model, prices),
                        stop_reason=response.stop_reason, api_request_id=response._request_id,
                        error=None, request=request, response=response.to_dict())

            if response.stop_reason == "refusal":
                raise RuntimeError("Claude declined this request.")
            if response.stop_reason == "max_tokens":
                raise RuntimeError("Claude's reply was cut off (max_tokens).")

            messages.append({"role": "assistant", "content": response.content})
            tool_uses = [b for b in response.content if b.type == "tool_use"]
            if not tool_uses:
                messages.append({"role": "user", "content": "Please finish by calling submit_draft."})
                continue

            results = []
            for block in tool_uses:
                if block.name == "submit_draft":
                    draft, problem = _build_draft(ctx, block.input)
                    trace.append({"tool": block.name, "input": block.input,
                                  "result": problem or "draft accepted"})
                    if problem:
                        draft = None
                        results.append({"type": "tool_result", "tool_use_id": block.id,
                                        "content": json.dumps({"error": problem}), "is_error": True})
                    else:
                        results.append({"type": "tool_result", "tool_use_id": block.id, "content": "ok"})
                    continue
                text, is_error = run_tool(ctx, block.name, dict(block.input))
                trace.append({"tool": block.name, "input": block.input, "result": json.loads(text)})
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": text, "is_error": is_error})
            if draft is not None:
                break
            messages.append({"role": "user", "content": results})
        else:
            raise RuntimeError(f"No draft after {MAX_TURNS} turns.")
    except Exception as exc:  # still log what the Claude calls cost
        error = f"{type(exc).__name__}: {exc}"

    # Output guardrail (code, not prompt): block any add/move the calendar rules don't allow,
    # before the draft is logged, returned, shown or approved.
    if draft is not None:
        draft = guardrail.check_draft(draft, as_of, include_approved)
        # Sender guardrail (code): an address that isn't a client's is always not_booking.
        draft = guardrail.check_sender(draft, sender_name, sender_email)

    output = draft if draft is not None else {"error": error}
    log_line, log_timestamp = write_log(email_text, output, model, in_tok, out_tok, seconds)
    write_calls(calls, log_line, log_timestamp)
    return {"draft": draft, "error": error, "trace": trace, "as_of": tools.fmt_time(as_of),
            "model": model, "input_tokens": in_tok, "output_tokens": out_tok, "seconds": round(seconds, 2),
            "request_id": request_id, "log_line": log_line, "log_timestamp": log_timestamp,
            "calls": len(calls)}


def _build_draft(ctx: tools.Context, args: dict) -> tuple[dict | None, str | None]:
    category = args.get("category")
    if category not in ("booking", "not_booking"):
        return None, "category must be booking or not_booking"
    if category == "not_booking":
        return {"category": "not_booking", "reply": "", "changes": [],
                "note_for_andrew": args.get("note_for_andrew", "")}, None
    by_id = {c["change_id"]: c for c in ctx.proposals}
    ids = args.get("change_ids") or []
    missing = [i for i in ids if i not in by_id]
    if missing:
        return None, f"Unknown change_ids {missing}; use ids returned by propose_change."
    reply = (args.get("reply") or "").strip()
    if not reply:
        return None, "A booking draft needs a reply."
    return {"category": "booking", "reply": reply, "changes": [by_id[i] for i in ids],
            "note_for_andrew": args.get("note_for_andrew", "")}, None


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: agent.py path/to/email.txt")
    result = handle_email(Path(sys.argv[1]).read_text(encoding="utf-8"))
    print(json.dumps({k: result[k] for k in ("draft", "error", "input_tokens", "output_tokens", "seconds")},
                     indent=2, ensure_ascii=False))
