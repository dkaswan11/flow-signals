"""Frozen pre-registration: weekly time-series momentum in BTC and ETH (docs/CRYPTO_TSMOM.md).

Written 2026-11-30 and committed before the 2017-2022 daily history was fetched and before
any run. Source: Liu & Tsyvinski, "Risks and Returns of Cryptocurrency" (RFS 2021; SSRN
2018, sample through mid-2018): past 1-4 week returns predict next-week returns. Rule: the
paper's longest significant horizon, 4 weeks, long or flat (no shorts, no leverage).

Disclosure: the Kronos study (2026-11-28) reported a daily 20-bar moving-average sign
baseline on BTC/ETH from 2024-07. This weekly 4-week rule is a different rule; the OOS
window below is fixed by the paper's date, not by anything seen.

Program-wide trials before: 76. This adds 1 (one two-asset portfolio rule) -> 77.
"""

from __future__ import annotations

ASSETS = ("BTCUSDT", "ETHUSDT")  # Binance spot daily klines, data.binance.vision
DATA = {"first_month": "2017-08", "last_month": "2026-10"}

RULE = {
    "lookback_days": 28,  # 4-week return, daily closes (UTC)
    # Weekly: decide at the close of each Sunday (UTC); execute at the next day's close.
    # Each asset is a 50% sleeve: long if its 28-day return > 0, else cash at 0% (an
    # exchange or brokerage cash balance; conservative for the strategy).
    "sleeve_weight": 0.5,
}

BENCHMARK = "50/50 BTC/ETH buy-and-hold, rebalanced on the same weekly schedule"

# Costs per side on traded notional.
COSTS = {
    # Primary (GO bar): spot-ETF-like access (IBIT/ETHA style): $0 commission, 2 bp
    # half-spread, 1 bp slippage, 0.25%/yr expense on held crypto.
    "etf": {"fee": 0.0, "half_spread": 0.0002, "slippage": 0.0001, "expense_per_year": 0.0025},
    # Stress (must still beat buy-and-hold): docs/COSTS.md Coinbase Advanced US taker.
    "coinbase": {"fee": 0.0090, "half_spread": 0.0001, "slippage": 0.0001, "expense_per_year": 0.0},
}

SPLITS = {
    "context": ("2017-09-15", "2018-12-31"),  # inside the paper's sample; reported only
    "oos": ("2019-01-01", "2026-10-31"),  # after the 2018 SSRN version
    "half_1": ("2019-01-01", "2022-12-31"),
    "half_2": ("2023-01-01", "2026-10-31"),
}

# GO (all, OOS, Sharpe of daily returns in excess of 13-week T-bills, 365-day):
GO = {
    "min_edge": 0.10,  # Sharpe(strategy, etf costs) - Sharpe(benchmark, etf costs)
    "ci_low_above_zero": True,  # paired circular block bootstrap, 95%
    "block": 7,
    "reps": 2000,
    "min_dsr": 0.95,  # over N_TRIALS, variance floor 1/n
    "edge_positive_at_coinbase": True,  # same edge > 0 with Coinbase costs on both books
    "both_halves_positive_edge": True,
    "ann": 365.0,
}

PRIOR_PROGRAM_TRIALS = 76
N_TRIALS = PRIOR_PROGRAM_TRIALS + 1  # 77
