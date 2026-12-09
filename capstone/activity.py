"""Read runs/calls.jsonl (one line per Claude API call) and add up usage and cost.

Cost per call = tokens from the API response x the prices entered in Settings.
A call recorded before prices were entered is costed with the current Settings
prices for its model; if there are none, its cost is unknown (None).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import settings
from agent import CALLS_FILE


@dataclass
class Totals:
    calls: int = 0
    drafts: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    uncosted: int = 0        # calls with no price available

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens


def load_calls() -> tuple[list[dict], int]:
    """All recorded calls (oldest first) and how many lines couldn't be read."""
    if not CALLS_FILE.exists():
        return [], 0
    calls, bad = [], 0
    for line in CALLS_FILE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            call = json.loads(line)
            call["local_time"] = datetime.fromisoformat(call["timestamp"]).astimezone().replace(tzinfo=None)
            calls.append(call)
        except (ValueError, KeyError):
            bad += 1
    return calls, bad


def call_cost(call: dict, prefs: dict | None = None) -> float | None:
    if call.get("cost_usd") is not None:
        return call["cost_usd"]
    return settings.cost(call["model"], call.get("input_tokens", 0), call.get("output_tokens", 0), prefs)


def totals(calls: list[dict], prefs: dict | None = None) -> Totals:
    prefs = prefs or settings.load()
    t = Totals(calls=len(calls), drafts=len({c["request_id"] for c in calls}))
    for c in calls:
        t.input_tokens += c.get("input_tokens", 0)
        t.output_tokens += c.get("output_tokens", 0)
        cost = call_cost(c, prefs)
        if cost is None:
            t.uncosted += 1
        else:
            t.cost += cost
    return t


def period_start(period: str, today: date | None = None) -> datetime:
    today = today or date.today()
    if period == "today":
        start = today
    elif period == "week":                       # weeks start on Monday
        start = today - timedelta(days=today.weekday())
    elif period == "month":
        start = today.replace(day=1)
    else:
        raise ValueError(period)
    return datetime.combine(start, datetime.min.time())


def in_period(calls: list[dict], period: str) -> list[dict]:
    start = period_start(period)
    return [c for c in calls if c["local_time"] >= start]
