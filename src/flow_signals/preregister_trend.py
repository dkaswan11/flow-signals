"""Frozen pre-registration: monthly multi-asset trend following (docs/TREND.md).

Written 2026-11-30 23:21 ET and committed before any ETF other than SPY or any T-bill
history before 2023 was fetched, and before any trend backtest was run. Also logged in
DECISIONS.md. Rule from Moskowitz, Ooi & Pedersen (2012, sample ends 2009): 12-month time-series
momentum, long-only for a retail account (no shorts, no leverage). Nothing is fit.

Program-wide trial count before this: 72 (flow-signals 60 on the stacked drafts + kalshi-edge
4 + ADR 8). This adds 1 -> 73. Own module so it doesn't conflict with drafts #9-#13.
"""

from __future__ import annotations

UNIVERSE = ("SPY", "EFA", "EEM", "TLT", "IEF", "GLD", "DBC", "VNQ")

TREND = {
    "lookback_days": 252,  # 12-month total return, adjusted closes (dividends reinvested)
    "vol_days": 63,  # trailing daily-return vol for inverse-vol weights
    # Long asset i iff its 12-month total return > the compounded T-bill return over the same
    # 252 days. Weight_i = (1/vol_i) / sum_j (1/vol_j) over all 8 assets; the slices of assets
    # out of trend sit in T-bills. Sum of weights = 1, no leverage, no shorts.
    "decide": "last trading day of each month, using closes up to and including that day",
    "execute": "close of the next trading day (one-day lag); held to the next execution",
    "cash": "13-week T-bill, Treasury daily bill rates (coupon equivalent), accrued / 252",
}

COSTS = {
    # Per side, on traded notional (weight change x equity). $0 commission (docs/COSTS.md).
    "half_spread": {"SPY": 0.0001, "default": 0.0002},
    "slippage": 0.0001,
    "stress_slippage_mult": 2.0,
}

BENCHMARKS = {
    "static_ew": "equal weight in all 8, rebalanced monthly on the same schedule (primary)",
    "static_invvol": "the same inverse-vol weights, always invested (isolates the trend switch)",
    "spy": "SPY buy and hold",
    "sixty_forty": "60% SPY / 40% IEF, rebalanced monthly",
}

SPLITS = {
    "context": ("2007-06-01", "2009-12-31"),  # inside the paper's sample; reported only
    "oos": ("2010-01-01", "2026-11-27"),  # post-publication; the GO bar uses this only
    "half_1": ("2010-01-01", "2017-12-31"),
    "half_2": ("2018-01-01", "2026-11-27"),
}

# GO bar: all must hold on the OOS span, net of costs at 1x, Sharpe of daily returns in
# excess of T-bills, 252-day annualisation.
GO = {
    "min_edge": 0.10,  # Sharpe(trend) - Sharpe(static_ew)
    "ci_low_above_zero": True,  # paired circular block bootstrap of that difference, 95%
    "block": 21,
    "reps": 2000,
    "seed": 38,
    "min_dsr": 0.95,  # over N_TRIALS, trial-Sharpe variance floored at 1/n_obs
    "edge_at_2x": 0.10,
    "both_halves_positive_edge": True,
}

PRIOR_PROGRAM_TRIALS = 72
N_TRIALS = PRIOR_PROGRAM_TRIALS + 1  # 73
