"""Compare Claude models for the capstone Trainer Booking Assistant.

Runs every case in week-06/test-cases.csv through capstone/agent.py handle_email
(include_approved=False, so every run starts from the same calendar) on each
model named with --models. PASS/FAIL is decided in code only, by check_case from
week-06/evaluate.py. The judge column is ignored and nothing asks for input.

For every case on every model, one JSON line is appended to runs/compare.jsonl
(timestamp, model, case_id, input, output, input_tokens, output_tokens, seconds,
result). The file is only ever appended to.

The closing table is computed from every run of each model in compare.jsonl,
past runs included, with costs from prices.csv. Everything printed is also
saved to --out.

Usage (from the repo root):
    .venv/bin/python week-07/compare.py --models claude-sonnet-5 claude-haiku-5-5 \
        --out week-07/runs/compare-1.txt [--volume 150]

The API key comes from the capstone's load_api_key (ANTHROPIC_API_KEY, or
API-Key.txt in the folder above the repository). It is never written to a file.
"""

import argparse
import csv
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import anthropic

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
CASES_FILE = REPO / "week-06" / "test-cases.csv"
PRICES_FILE = HERE / "prices.csv"
RUNS_LOG = HERE / "runs" / "compare.jsonl"


def load_week6_evaluate():
    """Load week-06/evaluate.py by path (capstone/ has its own evaluate.py)."""
    path = REPO / "week-06" / "evaluate.py"
    spec = importlib.util.spec_from_file_location("week06_evaluate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # also puts capstone/ on sys.path and imports agent
    return module


week06 = load_week6_evaluate()
check_case = week06.check_case
handle_email = week06.handle_email
load_api_key = week06.load_api_key


def load_prices() -> dict:
    with PRICES_FILE.open(newline="", encoding="utf-8") as f:
        return {row["model"]: (float(row["input_per_million"]), float(row["output_per_million"]))
                for row in csv.DictReader(f)}


def append_run(record: dict) -> None:
    RUNS_LOG.parent.mkdir(parents=True, exist_ok=True)
    with RUNS_LOG.open("a", encoding="utf-8") as f:   # append only, never rewrite
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def run_case(client, model: str, case: dict) -> tuple[dict, list[str]]:
    """Run one case on one model; return (log record, fail reasons)."""
    try:
        result = handle_email(case["request"], include_approved=False, model=model, client=client)
        reasons = check_case(case, result)
        output = result["draft"] if result["draft"] is not None else result["error"]
        in_tok, out_tok, seconds = result["input_tokens"], result["output_tokens"], result["seconds"]
    except Exception as exc:  # e.g. an unreadable Sent: line, raised before any Claude call
        output = f"{type(exc).__name__}: {exc}"
        reasons = [f"tool error: {output}"]
        in_tok = out_tok = 0
        seconds = 0.0

    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": model,
        "case_id": case["id"],
        "input": case["request"],
        "output": output,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "seconds": seconds,
        "result": "FAIL" if reasons else "PASS",
    }
    return record, reasons


def summary_table(models: list[str], prices: dict, volume: int) -> list[str]:
    """One row per model, from every run of that model in compare.jsonl."""
    runs = {m: [] for m in models}
    with RUNS_LOG.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rec = json.loads(line)
                if rec.get("model") in runs:
                    runs[rec["model"]].append(rec)

    rows = []
    for model in models:
        recs = runs[model]
        n = len(recs)
        in_price, out_price = prices[model]
        passed = sum(r["result"] == "PASS" for r in recs)
        avg_cost = sum((r["input_tokens"] * in_price + r["output_tokens"] * out_price) / 1_000_000
                       for r in recs) / n
        avg_seconds = sum(r["seconds"] for r in recs) / n
        rows.append((model, f"{passed} of {n}", f"${avg_cost:.5f}", f"{avg_seconds:.2f}",
                     f"${avg_cost * volume:,.2f}"))

    headers = ("Model", "Passed", "Avg cost/run", "Avg seconds", f"Monthly @ {volume:,}")
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    fmt = lambda cells: "  ".join(c.ljust(w) if i == 0 else c.rjust(w)
                                  for i, (c, w) in enumerate(zip(cells, widths)))
    out = [fmt(headers), "-" * len(fmt(headers))]
    out += [fmt(r) for r in rows]
    out.append(f"(from every run of each model in {RUNS_LOG.relative_to(REPO)})")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare Claude models on the Week 6 capstone test cases.")
    parser.add_argument("--models", nargs="+", required=True, help="model IDs to compare")
    parser.add_argument("--volume", type=int, default=150, help="requests a month (default 150)")
    parser.add_argument("--out", required=True, help="file to save the results to")
    args = parser.parse_args()

    prices = load_prices()
    unpriced = [m for m in args.models if m not in prices]
    if unpriced:
        sys.exit(f"No price in {PRICES_FILE.name} for: {', '.join(unpriced)}")

    with CASES_FILE.open(newline="", encoding="utf-8") as f:
        cases = list(csv.DictReader(f))

    client = anthropic.Anthropic(api_key=load_api_key())
    lines = []

    def emit(text: str = "") -> None:
        print(text, flush=True)
        lines.append(text)

    for model in args.models:
        emit(f"=== {model} ===")
        for case in cases:
            record, reasons = run_case(client, model, case)
            append_run(record)
            emit(f"{case['id']} PASS" if not reasons else f"{case['id']} FAIL: " + "; ".join(reasons))
        emit()

    for row in summary_table(args.models, prices, args.volume):
        emit(row)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved to {out}")


if __name__ == "__main__":
    main()
