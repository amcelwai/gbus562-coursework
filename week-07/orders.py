"""Ridgeway order reader: turn a customer's emailed order into order lines.

Usage:
    .venv/bin/python week-07/orders.py --from orders@blueherondiner.example \
        --email "Just send our usual order. Thanks!" [--model claude-sonnet-5]

The system prompt is ridgeway/order-prompt.txt, followed by ridgeway/catalog.csv
and ridgeway/standing-orders.csv. The API key is read at runtime from
API-Key.txt in the folder above the repository; it is never written anywhere.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import anthropic

HERE = Path(__file__).resolve().parent
RIDGEWAY = HERE / "ridgeway"
KEY_FILE = HERE.parent.parent / "API-Key.txt"  # outside the repo


def load_api_key() -> str:
    try:
        key = KEY_FILE.read_text().strip()
    except FileNotFoundError:
        sys.exit(f"API key file not found: {KEY_FILE}")
    if not key:
        sys.exit(f"API key file is empty: {KEY_FILE}")
    return key


def build_system_prompt() -> str:
    prompt = (RIDGEWAY / "order-prompt.txt").read_text().strip()
    catalog = (RIDGEWAY / "catalog.csv").read_text().strip()
    standing = (RIDGEWAY / "standing-orders.csv").read_text().strip()
    return (
        f"{prompt}\n\n"
        f"Catalog (catalog.csv):\n{catalog}\n\n"
        f"Standing orders (standing-orders.csv):\n{standing}"
    )


def extract_json(text: str):
    """Parse the reply as JSON, tolerating a ```json code fence around it."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else ""
        cleaned = cleaned.rsplit("```", 1)[0]
    return json.loads(cleaned)


def make_client() -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=load_api_key())


def read_order(client: anthropic.Anthropic, sender: str, email: str, model: str) -> dict:
    """Send one order email to Claude. Raises anthropic.APIError on API failures.

    Returns a dict with: reply (parsed JSON, or None if the reply wasn't JSON),
    text (raw reply), stop_reason, input_tokens, output_tokens, seconds.
    """
    start = time.perf_counter()
    response = client.messages.create(
        model=model,
        max_tokens=16000,
        system=build_system_prompt(),
        messages=[{"role": "user", "content": f"From: {sender}\n\n{email}"}],
    )
    seconds = time.perf_counter() - start

    text = "".join(b.text for b in response.content if b.type == "text")
    try:
        reply = extract_json(text)
    except json.JSONDecodeError:
        reply = None
    return {
        "reply": reply,
        "text": text,
        "stop_reason": response.stop_reason,
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
        "seconds": seconds,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Read a Ridgeway order email with Claude.")
    parser.add_argument("--from", dest="sender", required=True, help="customer's email address")
    parser.add_argument("--email", required=True, help="text of the customer's email")
    parser.add_argument("--model", default="claude-sonnet-5", help="Claude model (default: claude-sonnet-5)")
    args = parser.parse_args()

    client = make_client()
    try:
        result = read_order(client, args.sender, args.email, args.model)
    except anthropic.AuthenticationError:
        sys.exit("Authentication failed: check the key in API-Key.txt.")
    except anthropic.NotFoundError:
        sys.exit(f"Model not found: {args.model}")
    except anthropic.RateLimitError:
        sys.exit("Rate limited by the API; try again shortly.")
    except anthropic.APIStatusError as e:
        sys.exit(f"API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        sys.exit("Could not reach the Anthropic API.")

    if result["stop_reason"] == "refusal":
        print("Claude declined this request.", file=sys.stderr)
    elif result["stop_reason"] == "max_tokens":
        print("Warning: reply was cut off at max_tokens.", file=sys.stderr)

    if result["reply"] is not None:
        print(json.dumps(result["reply"], indent=2))
    else:
        print("Warning: reply was not valid JSON; raw reply follows.", file=sys.stderr)
        print(result["text"])

    print(f"\nInput tokens:  {result['input_tokens']}")
    print(f"Output tokens: {result['output_tokens']}")
    print(f"Seconds:       {result['seconds']:.2f}")


if __name__ == "__main__":
    main()
