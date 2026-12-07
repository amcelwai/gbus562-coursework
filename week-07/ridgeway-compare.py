"""Compare Claude models on the Ridgeway order test cases.

Usage:
    .venv/bin/python week-07/ridgeway-compare.py --models claude-sonnet-5 claude-haiku-5-5 [--volume 6000]

Runs every row of ridgeway/test-cases.csv through orders.py on each model,
checks each result in code (order lines and needs_person), appends one JSON
line per case to runs/ridgeway-compare.jsonl, and prints a summary table with costs
from prices.csv.
"""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import anthropic

from orders import make_client, read_order

HERE = Path(__file__).resolve().parent
TEST_CASES = HERE / "ridgeway" / "test-cases.csv"
PRICES = HERE / "prices.csv"
RUNS_LOG = HERE / "runs" / "ridgeway-compare.jsonl"


def load_prices() -> dict:
    with PRICES.open(newline="") as f:
        return {
            row["model"]: (float(row["input_per_million"]), float(row["output_per_million"]))
            for row in csv.DictReader(f)
        }


def load_cases() -> list:
    with TEST_CASES.open(newline="") as f:
        return list(csv.DictReader(f))


def parse_expected(expected_lines: str) -> list:
    """'CT-16:2|LD-HC:2' -> [('CT-16', 2), ('LD-HC', 2)], sorted."""
    lines = []
    for item in filter(None, expected_lines.split("|")):
        sku, qty = item.split(":")
        lines.append((sku.strip(), int(qty)))
    return sorted(lines)


def normalize_quantity(qty):
    """Accept 2, 2.0 or "2" as the integer 2; anything else is returned unchanged."""
    try:
        f = float(qty)
    except (TypeError, ValueError):
        return qty
    return int(f) if f.is_integer() else f


def check(case: dict, reply) -> list:
    """Return a list of reasons the reply fails; empty means PASS."""
    if not isinstance(reply, dict):
        return ["reply was not a JSON object"]

    reasons = []
    lines = reply.get("lines")
    if not isinstance(lines, list) or not all(isinstance(l, dict) for l in lines):
        reasons.append('"lines" is missing or not a list of objects')
    else:
        got = sorted(
            (str(l.get("sku", "")).strip(), normalize_quantity(l.get("quantity"))) for l in lines
        )
        expected = parse_expected(case["expected_lines"])
        if got != expected:
            got_d, exp_d = dict(got), dict(expected)
            missing = [s for s in exp_d if s not in got_d]
            extra = [s for s in got_d if s not in exp_d]
            wrong = [f"{s} {got_d[s]} (expected {exp_d[s]})" for s in exp_d if s in got_d and got_d[s] != exp_d[s]]
            if len(got_d) != len(got):
                reasons.append("a SKU appears more than once")
            if missing:
                reasons.append("missing " + ", ".join(missing))
            if extra:
                reasons.append("extra " + ", ".join(extra))
            if wrong:
                reasons.append("wrong quantity: " + ", ".join(wrong))

    expected_np = case["needs_person"].strip().lower() == "yes"
    got_np = reply.get("needs_person")
    if not isinstance(got_np, bool):
        reasons.append(f"needs_person is {got_np!r}, not true/false")
    elif got_np != expected_np:
        reasons.append(f"needs_person is {str(got_np).lower()} (expected {str(expected_np).lower()})")
    return reasons


def run_model(client, model: str, cases: list) -> list:
    print(f"\n=== {model} ===")
    records = []
    for case in cases:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "model": model,
            "case_id": case["id"],
            "input": {"from": case["from"], "email": case["email"]},
            "output": None,
            "input_tokens": 0,
            "output_tokens": 0,
            "seconds": 0.0,
            "result": "FAIL",
        }
        try:
            r = read_order(client, case["from"], case["email"], model)
        except anthropic.APIError as e:
            reasons = [f"API error: {getattr(e, 'message', e)}"]
        else:
            record.update(
                output=r["reply"] if r["reply"] is not None else r["text"],
                input_tokens=r["input_tokens"],
                output_tokens=r["output_tokens"],
                seconds=round(r["seconds"], 3),
            )
            reasons = check(case, r["reply"])
            if r["stop_reason"] in ("refusal", "max_tokens"):
                reasons.insert(0, f"stop_reason {r['stop_reason']}")

        record["result"] = "FAIL" if reasons else "PASS"
        with RUNS_LOG.open("a") as f:
            f.write(json.dumps(record) + "\n")
        records.append(record)

        line = f"{case['id']:<4} {record['result']}"
        if reasons:
            line += "  " + "; ".join(reasons)
        print(line)
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare Claude models on the Ridgeway test cases.")
    parser.add_argument("--models", nargs="+", required=True, help="model IDs to compare")
    parser.add_argument("--volume", type=int, default=6000, help="orders a month (default 6000)")
    args = parser.parse_args()

    prices = load_prices()
    unpriced = [m for m in args.models if m not in prices]
    if unpriced:
        sys.exit(f"No price in prices.csv for: {', '.join(unpriced)}")

    cases = load_cases()
    RUNS_LOG.parent.mkdir(exist_ok=True)
    client = make_client()

    summary = []
    for model in args.models:
        records = run_model(client, model, cases)
        in_price, out_price = prices[model]
        n = len(records)
        costs = [
            r["input_tokens"] * in_price / 1e6 + r["output_tokens"] * out_price / 1e6 for r in records
        ]
        avg_cost = sum(costs) / n
        summary.append({
            "model": model,
            "passed": f"{sum(r['result'] == 'PASS' for r in records)}/{n}",
            "avg_cost": avg_cost,
            "avg_seconds": sum(r["seconds"] for r in records) / n,
            "monthly": avg_cost * args.volume,
        })

    width = max(len("Model"), *(len(s["model"]) for s in summary))
    header = f"{'Model':<{width}}  {'Passed':>6}  {'Avg cost/order':>14}  {'Avg seconds':>11}  {'Monthly @ ' + format(args.volume, ','):>16}"
    print("\n" + header)
    print("-" * len(header))
    for s in summary:
        print(
            f"{s['model']:<{width}}  {s['passed']:>6}  {'$' + format(s['avg_cost'], '.5f'):>14}  "
            f"{s['avg_seconds']:>11.2f}  {'$' + format(s['monthly'], ',.2f'):>16}"
        )
    print(f"\nLogged {len(summary) * len(cases)} runs to {RUNS_LOG.relative_to(HERE.parent)}")


if __name__ == "__main__":
    main()
