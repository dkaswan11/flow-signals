"""Forward paper test of the AI decision layer (docs/AI_DECISION_LAYER.md). No broker.

Reviews each VRP paper-ledger entry logged today: the model sees the rule's candidate and
point-in-time features and says take/skip. Results go to data/paper/ai_reviews.csv next to
the rule's own decision, so the two can be compared once trades settle.

Default is the offline MockModel. `--live` uses Claude, and only when ANTHROPIC_API_KEY is
set (David adds it); calls are capped at AI_DAILY_CAP_USD (default $1/day) and logged to
data/ai/calls.jsonl. Not scheduled: switching it on needs David's yes (NEEDS_DECISION.md).

Usage: python scripts/ai_paper.py [--live]
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from flow_signals.ai.budget import CostLedger
from flow_signals.ai.harness import decide
from flow_signals.ai.keys import load_key
from flow_signals.ai.models import ClaudeModel, MockModel
from flow_signals.ai.records import DecisionInput
from flow_signals.preregister import VRP_PAPER

REVIEWS = Path("data/paper/ai_reviews.csv")


def candidate(row: pd.Series, asof: datetime) -> DecisionInput:
    dte = (pd.Timestamp(row["expiry"]) - pd.Timestamp(row["entry"])).days
    return DecisionInput(
        asof=asof,
        strategy="vrp_fly_vix",
        symbol="SPY",
        side="short",
        features={
            "spot": float(row["spot"]),
            "vix_pct_prior": float(row["vix_pct_prior"]),
            "gate_vix": bool(row["gate_vix"]),
            "credit_1x": float(row["credit_1x"]),
            "dte": float(dte),
        },
        rule_action="take" if bool(row["gate_vix"]) else "skip",
        context="Short SPY iron butterfly: ATM straddle with ~2% wings, held to expiry.",
    )


def main() -> None:
    live = "--live" in sys.argv
    key = load_key() if live else None
    if live and key is None:
        print("no ANTHROPIC_API_KEY found; running the offline mock instead", flush=True)
    model = ClaudeModel.from_key(key) if key is not None else MockModel()
    mode = "paper" if key is not None else "mock"
    ledger_path = Path(VRP_PAPER["ledger"])
    if not ledger_path.exists():
        print("no paper ledger yet")
        return
    entries = pd.read_csv(ledger_path, dtype={"entry": str, "expiry": str})
    done = set(pd.read_csv(REVIEWS, dtype={"entry": str})["entry"]) if REVIEWS.exists() else set()
    now = datetime.now(UTC)
    today = now.astimezone().strftime("%Y-%m-%d")
    rows = []
    for _, row in entries.iterrows():
        if row["entry"] in done or row["entry"] != today:
            continue  # live reviews only: past entries are never back-filled
        d = decide(candidate(row, now), model, CostLedger(), mode, now=now)
        rows.append(
            {
                "entry": row["entry"],
                "rule_action": "take" if row["gate_vix"] else "skip",
                "model": d.model_id,
                "mode": mode,
                "action": d.action,
                "size_mult": d.size_mult,
                "confidence": d.confidence,
                "rationale": d.rationale,
            }
        )
    if rows:
        REVIEWS.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows).to_csv(REVIEWS, mode="a", header=not REVIEWS.exists(), index=False)
    print(json.dumps({"reviewed": len(rows), "mode": mode}))


if __name__ == "__main__":
    main()
