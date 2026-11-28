"""Typed records for the AI decision layer. Frozen, validated at construction."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

ACTIONS = ("take", "skip")


@dataclass(frozen=True)
class DecisionInput:
    asof: datetime  # decision time (tz-aware); every feature is known at this time
    strategy: str
    symbol: str
    side: str  # "long" | "short"
    features: dict[str, float | bool]
    rule_action: str  # what the rule alone would do: "take" | "skip"
    context: str = ""

    def __post_init__(self) -> None:
        if self.asof.tzinfo is None:
            raise ValueError("asof must be timezone-aware")
        if self.rule_action not in ACTIONS:
            raise ValueError(f"rule_action must be one of {ACTIONS}")
        if self.side not in ("long", "short"):
            raise ValueError("side must be long or short")

    def to_dict(self) -> dict[str, Any]:
        return {
            "asof": self.asof.isoformat(),
            "strategy": self.strategy,
            "symbol": self.symbol,
            "side": self.side,
            "features": dict(self.features),
            "rule_action": self.rule_action,
            "context": self.context,
        }


@dataclass(frozen=True)
class Decision:
    action: str
    size_mult: float
    confidence: float
    rationale: str
    model_id: str

    def __post_init__(self) -> None:
        if self.action not in ACTIONS:
            raise ValueError(f"action must be one of {ACTIONS}")
        if not 0.0 <= self.size_mult <= 1.0:
            raise ValueError("size_mult must be in [0, 1] (never above the rule's size)")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be in [0, 1]")
        if self.action == "skip" and self.size_mult != 0.0:
            raise ValueError("a skip has size_mult 0")

    @staticmethod
    def fail_closed(model_id: str, why: str) -> Decision:
        return Decision("skip", 0.0, 0.0, f"fail-closed: {why}"[:500], model_id)


@dataclass(frozen=True)
class CallRecord:
    ts: str
    model_id: str
    mode: str  # "mock" | "paper" | "backtest"
    request: dict[str, Any]
    raw_output: str
    decision: dict[str, Any]
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
