"""App settings: the model to draft with and the token prices Andrew enters.

Stored in data/settings.json (local, not committed). Prices are US dollars per
million tokens, per model, and start empty: nothing here is a built-in price.
Reset test data does not touch this file.
"""

from __future__ import annotations

import json
import os
import tempfile

import tools

SETTINGS_FILE = tools.DATA_DIR / "settings.json"
DEFAULT_MODEL = "claude-sonnet-5"
# Model choices offered in Settings (any other model id can be typed in).
MODEL_CHOICES = ["claude-sonnet-5", "claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"]


def load() -> dict:
    data = {"model": DEFAULT_MODEL, "prices": {}}
    if SETTINGS_FILE.exists():
        data.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
    return data


def save(data: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=SETTINGS_FILE.parent, prefix=".settings-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, SETTINGS_FILE)


def model() -> str:
    return load()["model"] or DEFAULT_MODEL


def prices_for(model_id: str, data: dict | None = None) -> dict | None:
    """{"input": $/1M, "output": $/1M} entered for this model, or None if not entered yet."""
    p = (data or load())["prices"].get(model_id) or {}
    if p.get("input") is None or p.get("output") is None:
        return None
    return {"input": float(p["input"]), "output": float(p["output"])}


def cost(model_id: str, input_tokens: int, output_tokens: int, data: dict | None = None) -> float | None:
    """Dollars for one call: tokens from the API response x the prices in Settings."""
    prices = prices_for(model_id, data)
    if prices is None:
        return None
    return input_tokens / 1e6 * prices["input"] + output_tokens / 1e6 * prices["output"]
