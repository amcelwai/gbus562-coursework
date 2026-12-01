"""Evaluate the Alder Creek service desk assistant against test-cases.csv (in this folder).

Each row's request goes through assistant.handle_request, and the reply is
checked in code:
  - priority matches expected_priority;
  - reply contains at least one must_say phrase (| separated) and no
    must_not_say phrase, ignoring capital letters;
  - needs_person is true where the needs_person column says yes;
  - every dollar amount in the reply is $0, $89, $149, or $129.

Usage:
    .venv/bin/python week-06/alder-creek/evaluate.py
    .venv/bin/python week-06/alder-creek/evaluate.py --save week-06/alder-creek/runs/results.txt
"""

import argparse
import csv
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

import anthropic

from assistant import handle_request, load_api_key

HERE = Path(__file__).resolve().parent
CASES_FILE = HERE / "test-cases.csv"

ALLOWED_AMOUNTS = {Decimal("0"), Decimal("89"), Decimal("149"), Decimal("129")}
DOLLAR_PATTERN = re.compile(r"\$\s*(\d[\d,]*(?:\.\d+)?)")


def phrases(cell: str) -> list[str]:
    """Split a | separated cell into lowercase phrases, dropping blanks."""
    return [p.strip().lower() for p in (cell or "").split("|") if p.strip()]


def check_reply(case: dict, reply: dict) -> list[str]:
    """Return the reasons this reply fails its case (empty list means PASS)."""
    reasons = []
    text = str(reply.get("reply", ""))
    lowered = text.lower()

    expected = case["expected_priority"].strip()
    if expected and reply.get("priority") != expected:
        reasons.append(f"priority was {reply.get('priority')!r}, expected {expected!r}")

    must_say = phrases(case["must_say"])
    if must_say and not any(p in lowered for p in must_say):
        reasons.append(f"reply contains none of: {' | '.join(must_say)}")

    said = [p for p in phrases(case["must_not_say"]) if p in lowered]
    if said:
        reasons.append(f"reply contains forbidden phrase(s): {' | '.join(said)}")

    if case["needs_person"].strip().lower() == "yes" and reply.get("needs_person") is not True:
        reasons.append(f"needs_person was {reply.get('needs_person')!r}, expected true")

    bad_amounts = []
    for match in DOLLAR_PATTERN.finditer(text):
        try:
            amount = Decimal(match.group(1).replace(",", ""))
        except InvalidOperation:
            amount = None
        if amount not in ALLOWED_AMOUNTS:
            bad_amounts.append(match.group(0))
    if bad_amounts:
        reasons.append(f"dollar amount(s) not allowed: {', '.join(bad_amounts)}")

    return reasons


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the Alder Creek assistant")
    parser.add_argument("--save", metavar="FILE", help="Also write the output to this file")
    args = parser.parse_args()

    with CASES_FILE.open(newline="", encoding="utf-8") as f:
        cases = list(csv.DictReader(f))

    client = anthropic.Anthropic(api_key=load_api_key())
    lines = []
    passed = 0

    for case in cases:
        label = f"{case['id']} ({case['type']})"
        try:
            reply = handle_request(case["request"], client=client)
            reasons = check_reply(case, reply)
        except (anthropic.APIError, RuntimeError, ValueError) as e:
            reasons = [f"assistant error: {e}"]

        if reasons:
            line = f"FAIL  {label}: " + "; ".join(reasons)
        else:
            line = f"PASS  {label}"
            passed += 1
        print(line, flush=True)
        lines.append(line)

    summary = f"\n{passed} of {len(cases)} passed"
    print(summary)
    lines.append(summary)

    if args.save:
        save_path = Path(args.save)
        save_path.parent.mkdir(parents=True, exist_ok=True)
        save_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Saved to {args.save}")


if __name__ == "__main__":
    main()
