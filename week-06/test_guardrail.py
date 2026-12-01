"""Check the capstone output guardrail on made-up drafts (no Claude calls, nothing logged).

Each draft is passed straight to capstone/guardrail.py check_draft, as if the
agent had proposed it, using the plain sample calendar (approved changes in the
app are ignored). Drafts that break a calendar rule must come back "blocked";
valid ones must pass through unchanged.

Usage (from the repo root):
    .venv/bin/python week-06/test_guardrail.py
"""

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "capstone"))
import guardrail  # noqa: E402  (capstone/guardrail.py)

SENT = datetime(2026, 12, 2, 11, 0)   # Wednesday, December 2, 2026 11:00 AM


def draft(*changes):
    return {"category": "booking", "reply": "You're all set!", "changes": list(changes), "note_for_andrew": ""}


def add(start, gym):
    return {"action": "add", "client_id": "c01", "change_id": "x", "start": start, "gym": gym, "fee": 0}


# (name, draft, should it be blocked?)
CASES = [
    ("Monday (day off)", draft(add("2026-12-07T18:00", "clarendon")), True),
    ("Outside hours (Tue 3pm)", draft(add("2026-12-08T15:00", "courthouse")), True),
    ("Under 12 hours' notice", draft(add("2026-12-02T20:00", "courthouse")), True),
    ("Double booking (Sat 10am Clarendon)", draft(add("2026-12-05T10:00", "clarendon")), True),
    ("Travel buffer (Clarendon 7pm after Rosslyn 6pm)", draft(add("2026-12-09T19:00", "clarendon")), True),
    ("Two adds at the same time in one draft",
     draft(add("2026-12-08T19:00", "rosslyn"), add("2026-12-08T19:00", "rosslyn")), True),
    ("Valid add (Thu Dec 10 5pm Rosslyn)", draft(add("2026-12-10T17:00", "rosslyn")), False),
    ("Valid move (Hannah to Sun Dec 6 10am)",
     draft({"action": "move", "client_id": "c07", "session_id": "S033",
            "start": "2026-12-06T10:00", "gym": "rosslyn", "fee": 0}), False),
    ("Cancellation", draft({"action": "cancel", "client_id": "c11", "session_id": "S032",
                            "start": "2026-12-05T11:00", "gym": "clarendon", "fee": 0}), False),
]


def main() -> None:
    passed = 0
    for name, d, should_block in CASES:
        out = guardrail.check_draft(d, SENT, include_approved=False)
        blocked = out["category"] == "blocked"
        ok = blocked == should_block
        passed += ok
        got = out["note_for_andrew"] if blocked else "not blocked"
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {got}")
    print(f"Passed: {passed} of {len(CASES)}")
    sys.exit(0 if passed == len(CASES) else 1)


if __name__ == "__main__":
    main()
