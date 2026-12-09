"""Average cost per run from runs/log.jsonl, filtered by model.

Prices are US dollars per million tokens, from Anthropic's pricing page.
Check them on writeup day and update PRICES if they've changed.

Usage (from the repo root):
    .venv/bin/python capstone/cost.py                      # every model in the log
    .venv/bin/python capstone/cost.py --model claude-sonnet-5
    .venv/bin/python capstone/cost.py --model claude-sonnet-5 --per-month 150
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path

LOG_FILE = Path(__file__).resolve().parent / "runs" / "log.jsonl"

# Checked against https://platform.claude.com/docs/en/about-claude/pricing on 2026-12-09: unchanged.
# (Haiku 5.5 is $0.50 / $2.50 for prompts over 100K tokens; each call here is far below that.)
PRICES = {  # model: (input $/1M tokens, output $/1M tokens)
    "claude-sonnet-5": (2.00, 10.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-haiku-5-5": (0.10, 0.50),
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Average cost per run from the run log.")
    parser.add_argument("--model", help="only count runs that used this model")
    parser.add_argument("--per-month", type=float, default=150, help="emails per month for the projection (default 150)")
    args = parser.parse_args()

    if not LOG_FILE.exists():
        raise SystemExit(f"No log yet at {LOG_FILE}")
    runs = defaultdict(list)
    for line in LOG_FILE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            if not args.model or row["model"] == args.model:
                runs[row["model"]].append(row)
    if not runs:
        raise SystemExit(f"No runs for model {args.model!r} in {LOG_FILE}")

    for model, rows in runs.items():
        n = len(rows)
        avg_in = sum(r["input_tokens"] for r in rows) / n
        avg_out = sum(r["output_tokens"] for r in rows) / n
        avg_sec = sum(r["seconds"] for r in rows) / n
        print(f"{model}: {n} runs")
        print(f"  average tokens per run: {avg_in:,.0f} input, {avg_out:,.0f} output")
        print(f"  average Claude time per run: {avg_sec:.1f}s")
        if model in PRICES:
            p_in, p_out = PRICES[model]
            cost = avg_in / 1e6 * p_in + avg_out / 1e6 * p_out
            print(f"  prices: ${p_in:.2f} input / ${p_out:.2f} output per 1M tokens")
            print(f"  average cost per run: ${cost:.4f}")
            print(f"  at {args.per_month:g} emails/month: ${cost * args.per_month:.2f}/month")
        else:
            print("  (no price listed for this model; add it to PRICES)")


if __name__ == "__main__":
    main()
