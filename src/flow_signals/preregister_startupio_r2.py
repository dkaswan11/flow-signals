"""PRE-REGISTRATION: Startup.io ROUND 2 (docs/STARTUPIO_ROUND2_PREREGISTER.md). Frozen before any
outcome on the new stock data and before any scoring of these hypotheses.
"""

from __future__ import annotations

from typing import Any

ROUND1_EVALUATED = 109_474
PRIOR_CUMULATIVE = 110_054

STOCKS = (
    "ABCL",
    "RXRX",
    "CRSP",
    "VKTX",
    "MSTR",
    "COIN",
    "MARA",
    "IREN",
    "HOOD",
    "NVDA",
    "CRWV",
    "NBIS",
    "PLTR",
    "SMCI",
    "OKLO",
    "CRWD",
    "PANW",
    "ZS",
    "IONQ",
    "RGTI",
    "QBTS",
    "QUBT",
    "TSLA",
    "AMD",
)
ETFS = ("SPY", "QQQ", "IWM")
CRYPTO = ("BTC", "ETH")
SMALL_TIER = frozenset({"QUBT", "QBTS", "RGTI", "ABCL", "RXRX", "IREN", "MARA", "VKTX", "CRSP"})
COSTS = {
    "stock_large": {"per_side": 0.0005, "borrow_per_year": 0.003},
    "stock_small": {"per_side": 0.0015, "borrow_per_year": 0.03},
    "etf": {"per_side": 0.0002, "borrow_per_year": 0.003},
    "crypto": {"per_side": 0.0007},
    "crypto_us_retail": {"per_side": 0.009},
}
COST_STRESS = 2.0

WARMUP = {"1H": 250, "4H": 250, "1D": 250, "1W": 60}
DROP_LAST_SESSIONS = 3
STOCK_HOLDOUT = {"daily": "2025-06-01", "hourly": "2026-06-01", "end": None}
STOCK_WF = {"block_months": 6, "first_block_min_tickers": 8, "earliest": "2021-01-01"}

STATES = {
    "S": ("bravo_blue_live", "echo_bull_live", "mtn_ge3"),
    "S_light": ("bravo_blue_live", "echo_bull_live"),
    "S_bear": ("bravo_pink_live", "echo_bear_live"),
}
EXITS = {
    "E1": "first pink on the trigger timeframe (cont_down or pos_cross), next open",
    "E2": "E1 + Dynamic-level stop (Support - 0.25 ATR; shorts Resistance + 0.25 ATR)",
}
CAP_BARS = {"1H": 120, "4H": 60, "1D": 60, "1W": 26}

HYPOTHESES: dict[str, dict[str, Any]] = {
    "H1a": {
        "what": "60m trigger + 4H gate in S (2 TFs)",
        "universe": "stocks",
        "sides": (1, -1),
        "exits": ("E1", "E2"),
    },
    "H1b": {
        "what": "60m trigger + 4H + 1D gates in S (3 TFs)",
        "universe": "stocks",
        "sides": (1, -1),
        "exits": ("E1", "E2"),
    },
    "H1c": {
        "what": "60m trigger + 4H + 1D + 1W gates in S (4 TFs)",
        "universe": "stocks",
        "sides": (1, -1),
        "exits": ("E1", "E2"),
    },
    "H1L": {
        "what": "H1c with S_light (no Mountain) as the state",
        "universe": "stocks",
        "sides": (1,),
        "exits": ("E1", "E2"),
    },
    "H1d": {
        "what": "author ladder: 1D trigger + 1W gate in S",
        "universe": "stocks",
        "sides": (1, -1),
        "exits": ("E1", "E2"),
    },
    "H1e": {
        "what": "2-TF 60m trigger + 1D gate (ETF, crypto) + weekly-from-daily; in-sample-informed",
        "universe": "etf+crypto",
        "configs": 8,
    },
    "H2": {
        "what": "pooled daily author entries R1 W3, R1b W3, R5 X0.25% POS0.5 (round-1 params)",
        "universe": "stocks",
        "configs": 3,
    },
    "H10": {
        "what": "theme gate (D3) on H2 entries + hold-while-theme_hot",
        "universe": "stocks",
        "configs": 4,
    },
    "H3": {
        "what": "cross-sectional rank: top 3/5 x daily/weekly + top5-bottom5 weekly",
        "universe": "stocks",
        "configs": 5,
    },
    "H4": {
        "what": "filter/sizing on buy-and-hold: F1 S, F2 Mountain size, F3 Bravo live",
        "universe": "stocks+etf+crypto (daily)",
        "configs": 9,
    },
    "H5": {
        "what": "magnitude: |move|/ATR after 4 event types at h 5/20 vs non-events",
        "universe": "stocks (8) + etf/crypto (8), daily",
        "configs": 16,
    },
    "H6": {
        "what": "meta-label R1b/R5 proposals: L2 logistic and depth-3 tree, purged WF",
        "universe": "stocks",
        "configs": 2,
    },
    "H7": {
        "what": "crypto daily R1, R2, R4, R5, R5 round-1 best; in-sample-informed",
        "universe": "crypto",
        "configs": 5,
    },
    "H9": {
        "what": "D7a: R1b daily signal, 60m trigger entry (4 types x 1/3 days) vs D+1 open",
        "universe": "stocks (9) + etf (9)",
        "configs": 18,
    },
}


def n_configs() -> dict[str, int]:
    out = {}
    for k, h in HYPOTHESES.items():
        out[k] = h.get("configs") or len(h["sides"]) * len(h["exits"])
    return out


def trial_count() -> dict[str, int]:
    per = n_configs()
    n2 = sum(per.values())
    return {"per_hypothesis": per, "N2": n2, "cumulative": PRIOR_CUMULATIVE + n2}


H3_SCORE = "bravo_blue_live + echo_bull_live + flow_level/4 + 1[cont_up or neg_cross within 5 bars]"
H6_FEATURES = (
    "flow_level",
    "flow_value",
    "flow_value_slope5",
    "dist_dyn_support_atr",
    "dist_dyn_resistance_atr",
    "bars_since_last_diamond",
    "echo_mode_age",
    "aligned_tf_count",
    "rv20",
    "theme_score",
)
H6 = {"logit_C": 1.0, "tree_depth": 3, "embargo_bars": 5, "label": "net return > 0 under E1"}
H8_FIDELITY_BARS = {
    "flow_value_corr": 0.90,
    "event_f1": 0.80,
    "dyn_support_median_err": 0.005,
    "mountain_agreement": 0.80,
}
KEEP = {
    "wf_ci_above_zero": True,
    "holdout_min_trades_daily": 30,
    "holdout_min_trades_hourly": 60,
    "lag_k": (1, 2),
    "htf_extra_lag": 1,
    "min_dsr": 0.90,
    "cost_stress": COST_STRESS,
    "min_plateau_ratio": 0.5,
    "thin_label_below_eff_trades": 30,
}
