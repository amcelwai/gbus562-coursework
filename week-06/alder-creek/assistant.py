"""Alder Creek Heating & Cooling - service desk assistant.

Sends a customer's service request to Claude, using the system prompt in
assistant-prompt.txt followed by the service guide in service-guide.md
(both in this folder), and returns Claude's JSON reply.

Usage:
    .venv/bin/python week-06/alder-creek/assistant.py --request "Our heat isn't working."

The API key is read at runtime from the ANTHROPIC_API_KEY environment variable
if set, otherwise from API-Key.txt in the folder above the repository. It is
only held in memory and is never written to a file or printed.
"""

import argparse
import json
import os
import sys
from pathlib import Path

import anthropic

HERE = Path(__file__).resolve().parent
DATA_DIR = HERE
REPO_ROOT = HERE.parent.parent
KEY_DIR = REPO_ROOT.parent  # the folder above the repository

MODEL = "claude-opus-5-5"

# The JSON shape the assistant prompt asks for, enforced by structured outputs.
REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "priority": {
            "type": "string",
            "enum": ["Safety", "Emergency", "Urgent", "Routine"],
        },
        "reply": {"type": "string"},
        "needs_person": {"type": "boolean"},
    },
    "required": ["priority", "reply", "needs_person"],
    "additionalProperties": False,
}


def load_api_key() -> str:
    """Return the API key from the environment or API-Key.txt (never saved)."""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key:
        return key
    # Match the file name case-insensitively (API-Key.txt / api-key.txt).
    for path in KEY_DIR.iterdir():
        if path.is_file() and path.name.lower() == "api-key.txt":
            key = path.read_text(encoding="utf-8").strip()
            if key:
                return key
    sys.exit(f"No API key found: set ANTHROPIC_API_KEY or put API-Key.txt in {KEY_DIR}")


def build_system_prompt() -> str:
    """The assistant prompt followed by the service guide."""
    prompt = (DATA_DIR / "assistant-prompt.txt").read_text(encoding="utf-8").strip()
    guide = (DATA_DIR / "service-guide.md").read_text(encoding="utf-8").strip()
    return f"{prompt}\n\n{guide}"


def handle_request(request: str, client: anthropic.Anthropic | None = None) -> dict:
    """Send one customer service request to Claude and return its JSON reply."""
    if client is None:
        client = anthropic.Anthropic(api_key=load_api_key())

    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        system=build_system_prompt(),
        messages=[{"role": "user", "content": request}],
        output_config={
            "effort": "medium",
            "format": {"type": "json_schema", "schema": REPLY_SCHEMA},
        },
        # If a safety classifier declines, retry on a fallback model in the same call.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )

    if response.stop_reason == "refusal":
        raise RuntimeError("Claude declined to answer this request.")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Claude's reply was cut off before it finished.")

    text = next(block.text for block in response.content if block.type == "text")
    return json.loads(text)


def main() -> None:
    parser = argparse.ArgumentParser(description="Alder Creek service desk assistant")
    parser.add_argument("--request", required=True, help="The customer's service request text")
    args = parser.parse_args()

    try:
        reply = handle_request(args.request)
    except anthropic.AuthenticationError:
        sys.exit("Authentication failed: check your API key.")
    except anthropic.RateLimitError:
        sys.exit("Rate limited by the API: wait a moment and try again.")
    except anthropic.APIStatusError as e:
        sys.exit(f"API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        sys.exit("Could not reach the Anthropic API: check your connection.")
    except RuntimeError as e:
        sys.exit(str(e))

    print(json.dumps(reply, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
