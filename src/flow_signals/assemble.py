"""Turn a simulation plus forecast scores into the shared run record."""

from __future__ import annotations

from typing import Any

import numpy as np

from flow_signals.backtest import SimResult
from flow_signals.contracts import RunReport
from flow_signals.costs import CostSchedule
from flow_signals.metrics import block_bootstrap_ci, hit_rate, information_coefficient
from flow_signals.preregister import trial_count
from flow_signals.risk import RiskLimits


def _round(value: float) -> float:
    return round(float(value), 6)


def build_report(
    *,
    run_id: str,
    strategy: str,
    cost: CostSchedule,
    risk: RiskLimits,
    sim: SimResult,
    data_window: dict[str, str],
    score: np.ndarray,
    forward: np.ndarray,
    ann_factor: float,
    assumptions: dict[str, Any],
) -> dict[str, Any]:
    ci = block_bootstrap_ci(
        np.asarray(sim.daily_net, dtype=float),
        risk.starting_equity,
        ann_factor,
    )
    sharpe: dict[str, Any] | None = None
    extra: dict[str, Any] = {}
    if ci is not None:
        sharpe = {
            "value": round(ci["value"], 6),
            "ci_low": round(ci["ci_low"], 6),
            "ci_high": round(ci["ci_high"], 6),
            "ci_level": ci["ci_level"],
            "method": ci["method"],
        }
        extra["net_pnl_ci_low"] = round(ci["net_pnl_ci_low"], 6)
        extra["net_pnl_ci_high"] = round(ci["net_pnl_ci_high"], 6)
        extra["bootstrap_block"] = ci["block"]
        extra["bootstrap_seed"] = ci["seed"]
        extra["n_boot"] = ci["n_boot"]
    ic = information_coefficient(score, forward)
    hits = hit_rate(score, forward)
    body = {
        **assumptions,
        **extra,
        "spread_cost": _round(sim.spread_cost),
        "starting_equity": risk.starting_equity,
        "max_position": risk.max_position,
        "daily_loss_frac": risk.daily_loss_frac,
        "kill_switch": risk.kill_switch,
        "halted_days": sim.halted_days,
        "n_days": sim.n_days,
        "ann_factor": ann_factor,
        "fee_rate": cost.fee_rate,
        "half_spread_rate": cost.half_spread_rate,
        "slippage_rate": cost.slippage_rate,
        "fee_role": cost.fee_role,
        "cost_notes": cost.notes,
        "cost_identity": "net_pnl = gross_pnl - fees - slippage_cost - spread_cost",
        "max_drawdown_sign": "positive_fraction_of_peak_equity",
        "pnl_units": "dollars_on_fixed_notional",
        "information_coefficient": None if ic is None else round(ic, 6),
        "hit_rate": None if hits is None else round(hits, 6),
        "n_strategies_tried": assumptions.get("n_strategies_tried", trial_count()),
        "no_lookahead": True,
    }
    report = RunReport(
        run_id=run_id,
        strategy=strategy,
        venue=cost.venue,
        data_window=data_window,
        n_trades=sim.n_trades,
        gross_pnl=_round(sim.gross_pnl),
        fees=_round(sim.fees),
        slippage_cost=_round(sim.slippage_cost),
        net_pnl=_round(sim.net_pnl),
        max_drawdown=_round(sim.max_drawdown),
        sharpe=sharpe,
        turnover=_round(sim.turnover),
        assumptions=body,
    )
    return report.to_dict()
