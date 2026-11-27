"""Confluence scores, regime gates and size multipliers (docs/CONFLUENCE.md). Pure.

A `row` is one 5-minute feature row from `features.intraday.build_features` (a pandas
Series or a mapping). A missing input (NaN) never counts as a met confluence.
`ctx` is one session of the daily context: `gex`, `gex_pct`, `vix_prior_close`, `is_opex`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Literal

from flow_signals.preregister import CONFLUENCE

GateLabel = Literal["mr", "tr", "both", "none"]

# Values written in docs/CONFLUENCE.md but not in preregister.CONFLUENCE.
MR_STOP_MIN_ATR = 0.5  # "stop entry - max(0.5 ATR5, ...)"
MR_STOP_BUFFER_ATR = 0.1  # "... distance to the level + 0.1 ATR5"
TR_STOP_MIN_ATR = 0.5  # "at least 0.5 ATR5"
GEX_PCT_LOW, GEX_PCT_MID = 0.20, 0.50  # size 0.5 / 0.75 / 1.0
VIX_HALF_SIZE = 30.0  # "VIX > 30 x0.5"
EVENT_SIZE_MULT = 0.5  # VIX > 30 and OPEX multiplier
MR_SUPPORTS = ("pdl", "prior_val", "prior_poc", "orb_low")


def _num(row: Mapping[str, Any], key: str) -> float:
    value = row.get(key) if hasattr(row, "get") else row[key]
    try:
        out = float(value)
    except (TypeError, ValueError):
        return math.nan
    return out


def nearest_support(row: Mapping[str, Any]) -> tuple[str | None, float]:
    """The support level closest to the close: (name, level). (None, nan) if none known."""

    close = _num(row, "close")
    best: tuple[str | None, float] = (None, math.nan)
    best_dist = math.inf
    for name in MR_SUPPORTS:
        level = _num(row, name)
        if math.isfinite(level) and abs(close - level) < best_dist:
            best, best_dist = (name, level), abs(close - level)
    return best


def score_mr(row: Mapping[str, Any], params: Mapping[str, Any] = CONFLUENCE) -> tuple[int, dict]:
    """PB-MR: six equal-weight confluences."""

    close, atr5 = _num(row, "close"), _num(row, "atr5")
    _, level = nearest_support(row)
    items = {
        "vwap_stretch": _num(row, "vwap_z") <= float(params["mr_vwap_z"]),
        "near_support": abs(close - level) <= float(params["mr_level_atr"]) * atr5,
        "low_rvol": _num(row, "rvol") < float(params["mr_rvol_max"]),
        "cvd15_not_negative": _num(row, "cvd15_z") >= 0.0,
        "structure_not_down": row["structure"] in ("up", "range"),
        "vixy_easing": _num(row, "vixy_ret") <= 0.0,
    }
    return sum(bool(v) for v in items.values()), items


def score_tr(row: Mapping[str, Any], params: Mapping[str, Any] = CONFLUENCE) -> tuple[int, dict]:
    """PB-TR: six equal-weight confluences. Item 1 (ORB break) is mandatory: without it the
    score is 0 whatever the other items say; `items` still shows each one."""

    close = _num(row, "close")
    items = {
        "orb_break": close > _num(row, "orb_high"),
        "above_rising_vwap": _num(row, "vwap_z") > 0.0 and _num(row, "vwap_slope") > 0.0,
        "high_rvol": _num(row, "rvol") >= float(params["tr_rvol_min"]),
        "cvd30_strong": _num(row, "cvd30_z") >= float(params["tr_cvd_z_min"]),
        "structure_up": row["structure"] == "up",
        "above_pdh_or_poc": close > _num(row, "pdh") or close > _num(row, "prior_poc"),
    }
    score = sum(bool(v) for v in items.values()) if items["orb_break"] else 0
    return score, items


def mr_stop(entry: float, row: Mapping[str, Any]) -> float:
    """entry - max(0.5 ATR5, distance to the nearest support + 0.1 ATR5)."""

    atr5 = _num(row, "atr5")
    _, level = nearest_support(row)
    dist = abs(entry - level) + MR_STOP_BUFFER_ATR * atr5 if math.isfinite(level) else 0.0
    return entry - max(MR_STOP_MIN_ATR * atr5, dist)


def tr_stop(entry: float, row: Mapping[str, Any]) -> float:
    """The nearer of the ORB midpoint and sVWAP below the entry, at least 0.5 ATR5 away."""

    floor = TR_STOP_MIN_ATR * _num(row, "atr5")
    below = [entry - lv for lv in (_num(row, "orb_mid"), _num(row, "vwap")) if lv < entry]
    dist = min(below) if below else floor
    return entry - max(dist, floor)


def tr_target(entry: float, stop: float, params: Mapping[str, Any] = CONFLUENCE) -> float:
    return entry + float(params["tr_target_r"]) * (entry - stop)


def gate(name: str, ctx: Mapping[str, Any], params: Mapping[str, Any] = CONFLUENCE) -> GateLabel:
    """Which playbook a session may run. "none" when the gate's input is missing or zero."""

    if name == "nogate":
        return "both"
    if name == "gex":
        gex = _num(ctx, "gex")
        if not math.isfinite(gex) or gex == 0.0:
            return "none"
        return "mr" if gex > 0 else "tr"
    if name == "vix":
        vix = _num(ctx, "vix_prior_close")
        if not math.isfinite(vix):
            return "none"
        return "mr" if vix < float(params["vix_gate_level"]) else "tr"
    raise ValueError(f"unknown gate {name!r}")


def playbook_active(label: str, playbook: str) -> bool:
    return label == "both" or label == playbook


def size_multiplier(ctx: Mapping[str, Any]) -> float:
    """GEX percentile 0.5 / 0.75 / 1.0, x0.5 if VIX > 30, x0.5 on OPEX, capped at 1.

    A missing percentile takes the smallest bucket (0.5).
    """

    pct = _num(ctx, "gex_pct")
    if not math.isfinite(pct) or pct < GEX_PCT_LOW:
        mult = 0.5
    elif pct <= GEX_PCT_MID:
        mult = 0.75
    else:
        mult = 1.0
    if _num(ctx, "vix_prior_close") > VIX_HALF_SIZE:
        mult *= EVENT_SIZE_MULT
    if flag(ctx, "is_opex"):
        mult *= EVENT_SIZE_MULT
    return min(mult, 1.0)


def flag(ctx: Mapping[str, Any], key: str) -> bool:
    """True only for a real true value; NaN and missing are False."""

    value = ctx.get(key, False)
    if isinstance(value, float) and math.isnan(value):
        return False
    return bool(value)
