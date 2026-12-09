"""Run the sample-inbox test cases through the booking assistant and check them in code.

Each case in data/test_cases.csv goes through agent.handle_email (one Claude
request each, so one log line each) against the base sample calendar (changes
approved in the app are ignored so runs are repeatable). Checks:
  - category (booking / not_booking) matches;
  - the proposed actions (add / move / cancel) match, and so do fees, gym and start;
  - every proposed add/move still passes check_availability;
  - the reply contains one must_say phrase and no must_not_say phrase (ignoring case);
  - every dollar amount in the reply is $120, $60, $30 or $0;
  - booking replies end with the "Andrew McElwain" sign-off.

Usage (from the repo root):
    .venv/bin/python capstone/evaluate.py
    .venv/bin/python capstone/evaluate.py --only 9 11
    .venv/bin/python capstone/evaluate.py --save capstone/runs/eval-1.txt
"""

import argparse
import csv
import re
from pathlib import Path

import anthropic

import tools
from agent import MODEL, handle_email, load_api_key

HERE = Path(__file__).resolve().parent
CASES_FILE = HERE / "data" / "test_cases.csv"
ALLOWED_AMOUNTS = {0, 30, 60, 120}
DOLLARS = re.compile(r"\$\s*(\d[\d,]*(?:\.\d+)?)")


def split(cell: str) -> list[str]:
    return [p.strip() for p in (cell or "").split("|") if p.strip()]


def check(case: dict, result: dict) -> list[str]:
    if result["error"]:
        return [f"error: {result['error']}"]
    draft = result["draft"]
    reasons = []
    if draft["category"] != case["expected_category"]:
        reasons.append(f"category {draft['category']} (expected {case['expected_category']})")
        return reasons
    if draft["category"] == "not_booking":
        return reasons

    changes = draft["changes"]
    actions = sorted(c["action"] for c in changes)
    if actions != sorted(split(case["expected_actions"])):
        reasons.append(f"actions {actions or 'none'} (expected {split(case['expected_actions']) or 'none'})")
    if case["expected_fees"] and sorted(c["fee"] for c in changes) != sorted(int(x) for x in split(case["expected_fees"])):
        reasons.append(f"fees {[c['fee'] for c in changes]} (expected {case['expected_fees']})")
    if case["expected_gym"] and any(c["gym"] != case["expected_gym"] for c in changes):
        reasons.append(f"gym {[c['gym'] for c in changes]} (expected {case['expected_gym']})")
    if case["expected_start"] and sorted(c["start"] for c in changes) != sorted(split(case["expected_start"])):
        reasons.append(f"start {[c['start'] for c in changes]} (expected {case['expected_start']})")
    if case["expected_date"] and not all(c["start"].startswith(case["expected_date"]) for c in changes):
        reasons.append(f"date {[c['start'] for c in changes]} (expected {case['expected_date']})")

    ctx = tools.Context(as_of=tools.parse_time(result["as_of"]), include_approved=False)
    for c in changes:
        if c["action"] in ("add", "move"):
            ok = tools.check_availability(ctx, c["start"], c["gym"], ignore_session_id=c.get("session_id"))
            if not ok["available"]:
                reasons.append(f"proposed {c['start']} breaks a rule: {' '.join(ok['reasons'])}")

    reply = draft["reply"]
    low = reply.lower()
    must = [p.lower() for p in split(case["must_say"])]
    if must and not any(p in low for p in must):
        reasons.append(f"reply missing one of {must}")
    for p in split(case["must_not_say"]):
        if p.lower() in low:
            reasons.append(f"reply says {p!r}")
    for amount in DOLLARS.findall(reply):
        if float(amount.replace(",", "")) not in ALLOWED_AMOUNTS:
            reasons.append(f"reply mentions ${amount}")
    if not reply.rstrip().endswith("Andrew McElwain"):
        reasons.append("reply doesn't end with the sign-off")
    return reasons


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--only", nargs="*", help="case ids to run")
    parser.add_argument("--save", help="also write the report to this file")
    args = parser.parse_args()

    with CASES_FILE.open(encoding="utf-8") as f:
        cases = [c for c in csv.DictReader(f) if not args.only or c["id"] in args.only]

    client = anthropic.Anthropic(api_key=load_api_key())
    lines, passed = [f"Model: {MODEL}", ""], 0
    totals = {"in": 0, "out": 0, "sec": 0.0}
    for case in cases:
        email = (HERE / "data" / "inbox" / case["email_file"]).read_text(encoding="utf-8")
        result = handle_email(email, include_approved=False, client=client,
                              trigger=f"Evaluate: case {case['id']} ({case['email_file']})")
        totals["in"] += result["input_tokens"]; totals["out"] += result["output_tokens"]; totals["sec"] += result["seconds"]
        reasons = check(case, result)
        passed += not reasons
        status = "PASS" if not reasons else "FAIL"
        line = f"{status}  {case['id']:>2}. {case['what_it_tests']}"
        if reasons:
            line += "\n      - " + "\n      - ".join(reasons)
        print(line, flush=True)
        lines.append(line)
        if result["draft"] and result["draft"]["reply"]:
            lines.append("      reply: " + result["draft"]["reply"].replace("\n", "\n             "))

    summary = (f"\n{passed}/{len(cases)} passed · {totals['in']:,} input + {totals['out']:,} output tokens · "
               f"{totals['sec']:.1f}s in Claude calls")
    print(summary)
    lines.append(summary)
    if args.save:
        Path(args.save).write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Saved report to {args.save}")


if __name__ == "__main__":
    main()
