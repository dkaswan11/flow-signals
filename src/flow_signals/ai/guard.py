"""Look-ahead guard: an LLM may only be backtested on data after its training cutoff.

A model with no recorded cutoff here can't be backtested at all (forward paper only).
Add entries only from a cited source, and keep the buffer.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

BUFFER_DAYS = 60

# model_id -> (cutoff, source). Conservative: the cutoff is taken as the end of its month.
TRAINING_CUTOFFS: dict[str, tuple[date, str]] = {
    "claude-opus-5-5": (
        date(2026, 6, 30),
        "knowledge cutoff June 2026, as stated in the Claude Code system prompt for this "
        "model (read 2026-11-28); confirm against Anthropic's model docs before relying on it",
    ),
}


class LookaheadError(RuntimeError):
    """Raised when a decision would show a model data it may have trained on."""


def earliest_backtest_date(model_id: str) -> date:
    if model_id not in TRAINING_CUTOFFS:
        raise LookaheadError(
            f"{model_id}: no recorded training cutoff; forward paper only, no backtest"
        )
    return TRAINING_CUTOFFS[model_id][0] + timedelta(days=BUFFER_DAYS)


def check(model_id: str, mode: str, asof: datetime, now: datetime | None = None) -> None:
    """Raise unless a decision dated `asof` is allowed in `mode`."""
    if mode == "mock":
        return
    if mode == "backtest":
        first = earliest_backtest_date(model_id)
        if asof.date() < first:
            raise LookaheadError(
                f"{model_id}: backtest data at {asof.date()} is before {first} "
                f"(cutoff + {BUFFER_DAYS} days)"
            )
        return
    if mode == "paper":
        current = now or datetime.now(asof.tzinfo)
        if asof > current + timedelta(minutes=5):
            raise LookaheadError("paper decision dated in the future")
        if current - asof > timedelta(days=1):
            raise LookaheadError("paper decisions are made live, not back-filled")
        return
    raise ValueError(f"unknown mode {mode}")
