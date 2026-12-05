"""PRE-REGISTRATION: Startup.io confluence round (docs/STARTUPIO_PREREGISTER.md). Frozen before
any forward return was computed. Changing anything here after the freeze commit needs a new round.
"""

from __future__ import annotations

from itertools import combinations
from typing import Any

PRIOR_CUMULATIVE_TRIALS = 580
WARMUP_BARS = 250
DROP_LAST_SESSIONS = 3

EQUITIES = ("SPY", "QQQ", "IWM")
CRYPTO = ("BTC", "ETH")

SPLITS: dict[str, dict[str, Any]] = {
    "eq_1D": {
        "start": None,
        "discovery_end": "2024-11-29",
        "holdout": ("2024-12-02", "2026-12-01"),
    },
    "cr_1D": {
        "start": "2018-01-01",
        "discovery_end": "2024-11-30",
        "holdout": ("2024-12-01", "2026-12-01"),
    },
    "eq_1H": {
        "start": None,
        "discovery_end": "2026-05-29",
        "holdout": ("2026-06-01", "2026-12-01"),
    },
    "cr_1H": {
        "start": None,
        "discovery_end": "2026-05-31",
        "holdout": ("2026-06-01", "2026-12-01"),
    },
}
WALK_FORWARD = {
    "eq_1D": [(f"{y}-01-01", f"{y}-12-31") for y in range(2008, 2024)]
    + [("2024-01-01", "2024-11-29")],
    "cr_1D": [(f"{y}-01-01", f"{y}-12-31") for y in range(2021, 2024)]
    + [("2024-01-01", "2024-11-30")],
    "eq_1H": [
        ("2023-01-01", "2023-06-30"),
        ("2023-07-01", "2023-12-31"),
        ("2024-01-01", "2024-06-30"),
        ("2024-07-01", "2024-12-31"),
        ("2025-01-01", "2025-06-30"),
        ("2025-07-01", "2025-12-31"),
        ("2026-01-01", "2026-05-29"),
    ],
}

SCOPES = {
    "eq_1D_long": ("1D", EQUITIES, 1),
    "eq_1D_short": ("1D", EQUITIES, -1),
    "cr_1D_long": ("1D", CRYPTO, 1),
    "eq_1H_long": ("1H", EQUITIES, 1),
    "eq_1H_short": ("1H", EQUITIES, -1),
}
EXPLORATORY_SCOPES = {"cr_1H_long": ("1H", CRYPTO, 1)}

LONG_EVENTS = (
    "cont_up",
    "white_bull",
    "down_square",
    "xbar_down",
    "up_triangle",
    "down_circle",
    "oversold",
    "dr_break",
    "neg_cross",
    "fv_up0",
    "mtn_step_up",
    "mtn_to_strong",
)
SHORT_EVENTS = (
    "cont_down",
    "white_bear",
    "up_square",
    "xbar_up",
    "down_triangle",
    "up_circle",
    "overbought",
    "ds_break",
    "pos_cross",
    "fv_dn0",
)
LONG_STATES = (
    "bravo_blue_live",
    "echo_bull_live",
    "fv_pos",
    "fv_hi",
    "fv_lo",
    "above_ds",
    "above_dr",
    "mtn_gt0",
    "mtn_ge2",
    "mtn_ge3",
    "mtn_eq1",
    "mtn_eq2",
    "mtn_eq3",
    "mtn_eq4",
    "mtn_rising5",
    "mtn_falling5",
)
DAILY_ONLY_LONG_STATES = ("weekly_r1_live",)
SHORT_STATES = (
    "bravo_pink_live",
    "echo_bear_live",
    "fv_neg",
    "fv_hi",
    "fv_lo",
    "below_ds",
    "below_dr",
    "mtn_zero",
    "mtn_falling5",
)
PAIR_WINDOWS = (0, 1, 3)
FV_RANK_BARS = 500
FV_HI, FV_LO = 0.80, 0.20
MTN_SLOPE_BARS = 5
LONG_TRIPLES = [
    (e, m, s)
    for e in ("cont_up", "white_bull", "xbar_down", "dr_break")
    for m in ("mtn_ge2", "mtn_ge3", "mtn_rising5")
    for s in ("echo_bull_live", "fv_pos")
] + [
    ("neg_cross", m, s)
    for m in ("mtn_ge2", "mtn_ge3", "mtn_rising5")
    for s in ("bravo_blue_live", "above_ds")
]
SHORT_TRIPLES = [
    (e, s, m)
    for e in ("cont_down", "white_bear", "xbar_up", "ds_break")
    for s in ("echo_bear_live", "fv_neg")
    for m in ("mtn_zero", "mtn_falling5")
] + [
    ("pos_cross", m, s)
    for m in ("mtn_zero", "mtn_falling5")
    for s in ("bravo_pink_live", "below_dr")
]

ATR_BARS = 14
MAX_HOLD = 60
STAGE_A_EXIT = ("bracket", 2.0, 2.0, 20)
STAGE_A_MIN_TRADES = 30
TOP_K = 20
HOLDS = (1, 2, 3, 5, 10, 20)
BRACKET_STOPS = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)
BRACKET_R = (1.0, 1.5, 2.0, 3.0, 4.0, 5.0)
LEVEL_BUFFER_ATR = 0.25
SWING_N = (3, 5, 10, 20)
SMALL_R = (1.0, 2.0, 3.0)
PCT_STOPS = {"eq": (0.01, 0.02, 0.03), "cr": (0.03, 0.05, 0.08)}
SCALED = [(m, split) for m in (1.5, 2.0) for split in ((1 / 3, 1 / 3, 1 / 3), (0.5, 0.25, 0.25))]
TRAIL_ATR = (1.0, 2.0, 3.0)
LONG_SIGNAL_EXITS = (
    "opp_bravo",
    "echo_cross",
    "mtn_drop1",
    "mtn_zero",
    "author_order",
    "r1_both",
    "r1b_first",
    "close_below_level",
)
SHORT_SIGNAL_EXITS = (
    "opp_bravo",
    "echo_cross",
    "author_order",
    "r1_both",
    "r1b_first",
    "close_below_level",
)
MGMT_BASE = ("bracket", 2.0, 2.0, MAX_HOLD)
LONG_COUNTERS = (
    "cont_down",
    "pos_cross",
    "up_square",
    "up_circle",
    "mtn_drop1",
    "white_bear",
    "overbought",
    "xbar_up",
    "any_author",
)
SHORT_COUNTERS = (
    "cont_up",
    "neg_cross",
    "down_square",
    "down_circle",
    "white_bull",
    "oversold",
    "xbar_down",
    "any_author",
)
REACTIONS = ("exit_full", "exit_third", "exit_half", "stop_be", "stop_level", "tp_near")
CONFIRM_REACTIONS = ("add", "hold_tp", "add_hold_tp")
ADD_SIZE = 0.5
MAX_ADDS = 1
HOLD_TP_R = 3.0

AUTHOR_W = (0, 1, 2, 3, 5)
AUTHOR_T = (2, 3, 4)
AUTHOR_B = (5, 10, 15)
AUTHOR_D = (5, 10, 15)
AUTHOR_ER = (0.2, 0.3, 0.4)
ER_BARS = 20
AUTHOR_X = (0.0025, 0.005, 0.01)
AUTHOR_POS = (2 / 3, 1 / 2)
AUTHOR_EXITS = ("r1_both", "r1b_first", "author_order")
AUTHOR_CENTRAL = {
    "R1": {"W": 3},
    "R2": {"W": 3, "T": 3},
    "R3": {"B": 10, "D": 10, "ER": 0.3},
    "R4": {},
    "R5": {"X": 0.005, "POS": 2 / 3},
}
LAG_K = (-1, 0, 1, 2, 3, 5)

COSTS = {
    "eq": {"per_side": 0.0002, "borrow_per_year": 0.003},
    "cr": {"per_side": 0.0007},
    "cr_us_retail": {"per_side": 0.009},
}
COST_STRESS = 2.0
ANN = {"eq": 252.0, "cr": 365.0}
NULL_DRAWS = 200
RANDOM_BASELINE_DRAWS = 200
BOOT = {"block_days": 5, "draws": 2000, "seed": 38}
PBO_SPLITS = 16
KEEP = {
    "min_train_trades": 30,
    "min_oos_trades": 30,
    "min_holdout_trades_1d": 30,
    "min_holdout_trades_1h": 60,
    "min_dsr": 0.90,
    "max_null_p": 0.05,
    "lag1_min_share": 0.5,
    "random_baseline_pct": 0.90,
    "min_plateau_ratio": 0.5,
}


def long_entries(timeframe: str) -> list[tuple]:
    states = LONG_STATES + (DAILY_ONLY_LONG_STATES if timeframe == "1D" else ())
    out: list[tuple] = [("single", e) for e in LONG_EVENTS]
    out += [("pair", a, b, w) for a, b in combinations(LONG_EVENTS, 2) for w in PAIR_WINDOWS]
    out += [("filter", e, s) for e in LONG_EVENTS for s in states]
    out += [("triple", *t) for t in LONG_TRIPLES]
    return out


def short_entries() -> list[tuple]:
    out: list[tuple] = [("single", e) for e in SHORT_EVENTS]
    out += [("pair", a, b, w) for a, b in combinations(SHORT_EVENTS, 2) for w in PAIR_WINDOWS]
    out += [("filter", e, s) for e in SHORT_EVENTS for s in SHORT_STATES]
    out += [("triple", *t) for t in SHORT_TRIPLES]
    return out


def exits(side: int, asset: str) -> list[tuple]:
    out: list[tuple] = [("hold", h) for h in HOLDS]
    out += [("signal", s) for s in (LONG_SIGNAL_EXITS if side == 1 else SHORT_SIGNAL_EXITS)]
    out += [("bracket", m, r, MAX_HOLD) for m in BRACKET_STOPS for r in BRACKET_R]
    out += [("level", r) for r in SMALL_R] + [("level", "opposite")]
    out += [("swing", n, r) for n in SWING_N for r in SMALL_R]
    out += [("pct", p, r) for p in PCT_STOPS[asset] for r in SMALL_R]
    out += [("scaled", m, split) for m, split in SCALED]
    out += [("trail_atr", k) for k in TRAIL_ATR] + [("trail_level",)]
    return out


def managements(side: int) -> list[tuple]:
    counters = LONG_COUNTERS if side == 1 else SHORT_COUNTERS
    out: list[tuple] = [("counter", c, r) for c in counters for r in REACTIONS]
    out += [("confirm", r) for r in CONFIRM_REACTIONS]
    return out


def stage_b_variants(side: int, asset: str) -> list[tuple]:
    return [("exit", e) for e in exits(side, asset)] + [("mgmt", m) for m in managements(side)]


def author_configs(timeframe: str) -> list[tuple]:
    out: list[tuple] = []
    for x in AUTHOR_EXITS:
        out += [("R1", w, x) for w in AUTHOR_W]
        out += [("R2", w, t, x) for w in AUTHOR_W for t in AUTHOR_T]
        out += [("R3", b, d, er, x) for b in AUTHOR_B for d in AUTHOR_D for er in AUTHOR_ER]
        out += [("R4", x)]
        out += [("R5", xx, p, x) for xx in AUTHOR_X for p in AUTHOR_POS]
        if timeframe == "1D":
            out += [("R1w", w, x) for w in AUTHOR_W]
            out += [("R2w", w, t, x) for w in AUTHOR_W for t in AUTHOR_T]
    return out


def central_author_entries() -> list[tuple]:
    return [
        ("R1", 3, None),
        ("R2", 3, 3, None),
        ("R3", 10, 10, 0.3, None),
        ("R4", None),
        ("R5", 0.005, 2 / 3, None),
    ]


def trial_count() -> dict[str, int]:
    stage_a = stage_b = author = author_b = 0
    for _scope, (tf, syms, side) in SCOPES.items():
        n_ent = len(long_entries(tf)) if side == 1 else len(short_entries())
        asset = "cr" if syms == CRYPTO else "eq"
        stage_a += n_ent * len(syms)
        stage_b += TOP_K * len(stage_b_variants(side, asset)) * len(syms)
    for tf, syms in (("1D", EQUITIES + CRYPTO), ("1H", EQUITIES + CRYPTO)):
        author += len(author_configs(tf)) * len(syms)
        for s in syms:
            asset = "cr" if s in CRYPTO else "eq"
            author_b += len(central_author_entries()) * len(stage_b_variants(1, asset))
    total = stage_a + stage_b + author + author_b
    return {
        "stage_a": stage_a,
        "stage_b_full_discovery": stage_b,
        "author_family": author,
        "author_central_x_stage_b": author_b,
        "this_round": total,
        "cumulative": PRIOR_CUMULATIVE_TRIALS + total,
    }
