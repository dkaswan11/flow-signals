"""TPC-1 rules v1.1 (v1.0 plus C6 = VRP >= 0, A needs >= 4 of 6, greek tags logged only)."""

from __future__ import annotations

from typing import Any

RULES_VERSION = "TPC-1 v1.1"
ETFS = (
    "SPY",
    "QQQ",
    "IWM",
    "DIA",
    "XLK",
    "XLF",
    "XLE",
    "XLV",
    "XLI",
    "XLY",
    "XLP",
    "XLU",
    "XLB",
    "XLC",
    "SMH",
)
STOCKS = ("AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "AVGO", "JPM", "LLY", "XOM")
UNIVERSE = ETFS + STOCKS
GROUPS = {
    "index": frozenset({"SPY", "QQQ", "DIA", "IWM"}),
    "tech": frozenset(
        {"XLK", "SMH", "AAPL", "MSFT", "NVDA", "AVGO", "GOOGL", "META", "AMZN", "XLC"}
    ),
}
RULES: dict[str, Any] = {
    "sma_trend": 200,
    "mom_from": 252,
    "mom_to": 21,
    "rsi_trigger": 10.0,
    "near_miss_rsi": 20.0,
    "vix_window": 252,
    "vix_ratio_calm": 0.95,
    "rs_days": 63,
    "breadth_min": 0.60,
    "support_touch": 1.01,
    "support_floor": 0.98,
    "support_atr": 0.5,
    "support_low_days": 20,
    "vrp_min": 0.0,
    "a_min_score": 4,
    "n_confluences": 6,
    "stop_atr": 2.0,
    "target_r": 1.5,
    "exit_sma": 5,
    "time_stop": 7,
    "equity": 5000.0,
    "risk_frac": 0.0075,
    "notional_cap": 0.25,
    "max_open": 4,
    "max_new": 2,
    "max_per_group": 2,
    "day_loss_frac": 0.02,
    "dd_halt_frac": 0.10,
    "reduced_size": 0.5,
    "cost_bp_etf": 2.0,
    "cost_bp_stock": 3.0,
    "capvol_ratio": 1.5,
    "div_days": 10,
    "bars_lookback_days": 420,
}


def cost_bp(symbol: str) -> float:
    return RULES["cost_bp_etf"] if symbol in ETFS else RULES["cost_bp_stock"]


def group_of(symbol: str) -> str | None:
    return next((g for g, members in GROUPS.items() if symbol in members), None)
