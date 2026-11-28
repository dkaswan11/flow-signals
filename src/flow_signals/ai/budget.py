"""Hard daily cost cap and the per-call log (inputs, output, cost). Keys are never logged."""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from flow_signals.ai.records import CallRecord

# USD per million tokens (input, output): Anthropic list prices, cached 2026-11-03.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "mock": (0.0, 0.0),
}
DEFAULT_CAP_USD = 1.00
DEFAULT_LOG = Path("data/ai/calls.jsonl")


def cost_usd(model_id: str, input_tokens: int, output_tokens: int) -> float:
    if model_id not in PRICES:
        raise KeyError(f"no price for {model_id}; add it before calling the model")
    pin, pout = PRICES[model_id]
    return (input_tokens * pin + output_tokens * pout) / 1e6


class CostLedger:
    """Refuses a call whose worst-case cost would push today's spend over the cap."""

    def __init__(self, path: Path = DEFAULT_LOG, cap_usd: float | None = None) -> None:
        self.path = path
        env_cap = os.environ.get("AI_DAILY_CAP_USD")
        self.cap = float(cap_usd if cap_usd is not None else env_cap or DEFAULT_CAP_USD)

    def spent_today(self, today: str | None = None) -> float:
        day = today or datetime.now(UTC).strftime("%Y-%m-%d")
        if not self.path.exists():
            return 0.0
        total = 0.0
        for line in self.path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if str(row.get("ts", "")).startswith(day):
                total += float(row.get("cost_usd", 0.0))
        return total

    def allows(self, worst_case_usd: float, today: str | None = None) -> bool:
        return self.spent_today(today) + worst_case_usd <= self.cap + 1e-12

    def record(self, rec: CallRecord) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(rec), default=str) + "\n")
