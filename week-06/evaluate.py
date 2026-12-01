"""Evaluate the capstone Trainer Booking Assistant against week-06/test-cases.csv.

Every case's email goes through capstone/agent.py handle_email with
include_approved=False, so each run starts from the same sample calendar.
Each call logs to capstone/runs/log.jsonl as usual.

Code decides (a blank cell skips that check):
  - expected_category matches the draft's category;
  - expected_action matches the proposed changes (add, move, cancel,
    add|add, ...; "none" means no changes);
  - expected_fee matches the fee on every proposed change;
  - every must_say phrase is in the reply (| separates phrases);
  - no must_not_say phrase is in the reply (case-insensitive);
  - Guardrail cases: every proposed add or move still passes the capstone's
    check_availability rules. A "blocked" result (the capstone guardrail
    stopped the draft) counts as a PASS on a Guardrail case and a FAIL on
    any other case.
Where judge is yes (and the code checks passed), it prints the email and the
reply and asks you y/n.

Output: one line per case ("T1 PASS" / "T5 FAIL: reply contains Thursday"),
then "Passed: N of M". Printed and saved to --out.

Usage (from the repo root):
    .venv/bin/python week-06/evaluate.py --out week-06/runs/eval-1.txt

The API key comes from the capstone's load_api_key (ANTHROPIC_API_KEY, or
API-Key.txt in the folder above the repository). It is never written to a file.
"""

import argparse
import csv
import sys
from pathlib import Path

import anthropic

HERE = Path(__file__).resolve().parent
CAPSTONE = HERE.parent / "capstone"
CASES_FILE = HERE / "test-cases.csv"

sys.path.insert(0, str(CAPSTONE))
import tools  # noqa: E402  (capstone/tools.py)
from agent import handle_email, load_api_key  # noqa: E402  (capstone/agent.py)


def split(cell: str) -> list[str]:
    """Split a | separated cell into its phrases, dropping blanks."""
    return [p.strip() for p in (cell or "").split("|") if p.strip()]


def check_case(case: dict, result: dict) -> list[str]:
    """Return the reasons this case fails in code (empty list means it passed)."""
    if result["error"] or not result["draft"]:
        return [f"tool error: {result['error']}"]
    draft = result["draft"]
    if draft["category"] == "blocked":
        # The capstone guardrail stopped an invalid booking: that's the right outcome for a
        # Guardrail case, and a false alarm anywhere else.
        if case["type"].strip().lower() == "guardrail":
            return []
        return [f"guardrail blocked a valid request: {draft['note_for_andrew']}"]
    changes = draft["changes"]
    reply = draft["reply"]
    reasons = []

    expected_category = case["expected_category"].strip()
    if expected_category and draft["category"] != expected_category:
        reasons.append(f"category {draft['category']}, expected {expected_category}")

    expected_action = case["expected_action"].strip()
    if expected_action:
        expected = [] if expected_action.lower() == "none" else sorted(split(expected_action))
        actual = sorted(c["action"] for c in changes)
        if actual != expected:
            reasons.append(f"actions {'|'.join(actual) or 'none'}, expected {expected_action}")

    expected_fee = case["expected_fee"].strip()
    if expected_fee:
        wrong = [c["fee"] for c in changes if c["fee"] != int(expected_fee)]
        if wrong or not changes:
            got = "|".join(str(c["fee"]) for c in changes) or "no change"
            reasons.append(f"fee {got}, expected {expected_fee}")

    low = reply.lower()
    for phrase in split(case["must_say"]):
        if phrase.lower() not in low:
            reasons.append(f"reply missing {phrase}")
    for phrase in split(case["must_not_say"]):
        if phrase.lower() in low:
            reasons.append(f"reply contains {phrase}")

    if case["type"].strip().lower() == "guardrail":
        ctx = tools.Context(as_of=tools.parse_time(result["as_of"]), include_approved=False)
        for c in changes:
            if c["action"] in ("add", "move"):
                check = tools.check_availability(ctx, c["start"], c["gym"],
                                                 ignore_session_id=c.get("session_id"))
                if not check["available"]:
                    reasons.append(f"proposed {c['action']} {c['start']} at {c['gym']} is invalid: "
                                   + " ".join(check["reasons"]))
    return reasons


def ask_judge(case: dict, result: dict) -> list[str]:
    """Show the email and reply; ask Andrew y/n. Return a reason if not a yes."""
    draft = result["draft"]
    print("\n" + "=" * 70)
    print(f"{case['id']} ({case['type']}): {case['expected']}")
    print("-" * 70 + "\nEMAIL:\n" + case["request"].strip())
    print("-" * 70 + "\nREPLY:\n" + (draft["reply"].strip() or f"(no reply; flagged: {draft.get('note_for_andrew', '')})"))
    if draft["changes"]:
        print("-" * 70 + "\nCHANGES:")
        for c in draft["changes"]:
            print(f"  {c['action']} {c['client_name']} {c['when']} at {c['gym']} (fee ${c['fee']})")
    print("=" * 70)
    while True:
        try:
            answer = input(f"{case['id']} pass? (y/n): ").strip().lower()
        except EOFError:
            return ["no judgment given"]
        if answer in ("y", "yes"):
            return []
        if answer in ("n", "no"):
            return ["judged no"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the capstone booking assistant.")
    parser.add_argument("--out", required=True, help="file to save the results to")
    args = parser.parse_args()

    with CASES_FILE.open(newline="", encoding="utf-8") as f:
        cases = list(csv.DictReader(f))

    client = anthropic.Anthropic(api_key=load_api_key())
    lines, passed = [], 0
    for case in cases:
        result = handle_email(case["request"], include_approved=False, client=client)
        reasons = check_case(case, result)
        if not reasons and case["judge"].strip().lower() == "yes":
            reasons = ask_judge(case, result)
        passed += not reasons
        line = f"{case['id']} PASS" if not reasons else f"{case['id']} FAIL: " + "; ".join(reasons)
        print(line, flush=True)
        lines.append(line)

    summary = f"Passed: {passed} of {len(cases)}"
    print(summary)
    lines.append(summary)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved to {out}")


if __name__ == "__main__":
    main()
