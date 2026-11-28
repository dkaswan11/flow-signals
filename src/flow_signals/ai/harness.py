"""Run one decision through the guard, the cost cap and the call log."""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime

from flow_signals.ai import guard
from flow_signals.ai.budget import PRICES, CostLedger, cost_usd
from flow_signals.ai.models import DecisionModel
from flow_signals.ai.records import CallRecord, Decision, DecisionInput

WORST_PRICE = max(PRICES.values())  # a server-side fallback may bill another model


def decide(
    inp: DecisionInput,
    model: DecisionModel,
    ledger: CostLedger,
    mode: str,
    now: datetime | None = None,
) -> Decision:
    """Guard -> cap -> call -> log. Returns the decision; never raises on model errors."""
    guard.check(model.model_id, mode, inp.asof, now)  # look-ahead is a hard error
    ts = (now or datetime.now(UTC)).astimezone(UTC).isoformat()
    tin, tout = model.worst_case_tokens(inp)
    worst = (tin * WORST_PRICE[0] + tout * WORST_PRICE[1]) / 1e6
    if not ledger.allows(worst, ts[:10]):
        decision = Decision.fail_closed(model.model_id, "daily cost cap reached")
        ledger.record(
            CallRecord(ts, model.model_id, mode, inp.to_dict(), "", asdict(decision), error="cap")
        )
        return decision
    try:
        decision, raw, n_in, n_out, served = model.decide(inp)
        price_model = served if served in PRICES else model.model_id
        cost = cost_usd(price_model, n_in, n_out) if price_model in PRICES else worst
        rec = CallRecord(ts, served, mode, inp.to_dict(), raw, asdict(decision), n_in, n_out, cost)
    except Exception as exc:  # network/API errors fail closed and are logged, not raised
        decision = Decision.fail_closed(model.model_id, exc.__class__.__name__)
        rec = CallRecord(
            ts,
            model.model_id,
            mode,
            inp.to_dict(),
            "",
            asdict(decision),
            error=f"{exc.__class__.__name__}: {str(exc)[:200]}",
        )
    ledger.record(rec)
    return decision
