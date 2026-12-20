"""TPC-1 setups for one day t: gate, trigger, six confluences, grade and logged tags.

Missing inputs make a confluence NA (counted as 0 in the score, written as NA). Greek tags are
logged only and never change the grade or the trade decision.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pandas as pd

from flow_signals.tpc1.calendar import calendar_clear
from flow_signals.tpc1.rules import RULES, UNIVERSE
from flow_signals.vps1.gates import is_opex_thu_fri, opex_day


@dataclass(frozen=True)
class Regime:
    vix: float | None
    vix_median: float | None
    vix_pct: float | None
    vix3m: float | None
    spy_rv20: float | None
    gex: float | None

    @property
    def vix_ratio(self) -> float | None:
        if self.vix is None or not self.vix3m:
            return None
        return self.vix / self.vix3m

    @property
    def vrp(self) -> float | None:
        return None if self.vix is None or self.spy_rv20 is None else self.vix - self.spy_rv20

    @property
    def iv_stress(self) -> bool | None:
        r, p = self.vix_ratio, self.vix_pct
        if r is None and p is None:
            return None
        return bool((r is not None and r >= 1.0) or (p is not None and p >= 0.80))

    @property
    def gex_neg(self) -> bool | None:
        return None if self.gex is None else self.gex < 0


@dataclass
class Setup:
    row: dict[str, Any]
    grade: str
    score: int
    rsi2: float
    taken: int = 0
    skip_reason: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def _num(x: Any) -> float | None:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _bit(x: bool | None) -> str:
    return "NA" if x is None else str(int(bool(x)))


def at_day(feats: pd.DataFrame, day: str) -> pd.Series | None:
    rows = feats[feats["date"] == day]
    return None if rows.empty else rows.iloc[-1]


def breadth(all_feats: dict[str, pd.DataFrame], day: str) -> float | None:
    above = []
    for sym in UNIVERSE:
        f = all_feats.get(sym)
        r = at_day(f, day) if f is not None else None
        if r is not None and _num(r["sma50"]) is not None:
            above.append(float(r["close"]) > float(r["sma50"]))
    return sum(above) / len(above) if len(above) >= len(UNIVERSE) // 2 else None


def confluences(
    sym: str, r: pd.Series, spy: pd.Series | None, br: float | None, reg: Regime, day: date
) -> dict[str, bool | None]:
    vix, med, ratio = reg.vix, reg.vix_median, reg.vix_ratio
    c1: bool | None
    if vix is None or (med is None and ratio is None):
        c1 = None
    else:
        c1 = bool(
            (med is not None and vix <= med)
            or (ratio is not None and ratio < RULES["vix_ratio_calm"])
        )
    close, sma50 = float(r["close"]), _num(r["sma50"])
    if sym == "SPY":
        c2 = None if sma50 is None else close > sma50
    else:
        own, ref = _num(r["ret63"]), _num(spy["ret63"]) if spy is not None else None
        c2 = None if own is None or ref is None else own > ref
    c3 = None if br is None else br >= RULES["breadth_min"]
    atr, low20, low = _num(r["atr14"]), _num(r["low20"]), float(r["low"])
    if sma50 is None or atr is None or low20 is None:
        c4 = None
    else:
        tag50 = low <= sma50 * RULES["support_touch"] and close >= sma50 * RULES["support_floor"]
        near_low = low20 <= close <= low20 + RULES["support_atr"] * atr
        c4 = bool(tag50 or near_low)
    c5 = calendar_clear(day)
    vrp = reg.vrp
    c6 = None if vrp is None else vrp >= RULES["vrp_min"]
    return {"C1": c1, "C2": c2, "C3": c3, "C4": c4, "C5": c5, "C6": c6}


def grade_of(g: bool, t: bool, rsi2: float, score: int) -> str | None:
    if g and t:
        return "A" if score >= RULES["a_min_score"] else "B"
    if (g and RULES["rsi_trigger"] <= rsi2 < RULES["near_miss_rsi"]) or (t and not g):
        return "N"
    return None


def scan_day(
    all_feats: dict[str, pd.DataFrame],
    day: date,
    reg: Regime,
    greek_tags: dict[str, dict[str, Any]] | None = None,
) -> list[Setup]:
    ds = day.isoformat()
    spy = at_day(all_feats["SPY"], ds) if "SPY" in all_feats else None
    br = breadth(all_feats, ds)
    out = []
    opex = opex_day(day.year, day.month)
    for sym in UNIVERSE:
        f = all_feats.get(sym)
        r = at_day(f, ds) if f is not None else None
        if r is None:
            continue
        sma200, mom, rsi2 = _num(r["sma200"]), _num(r["mom12_1"]), _num(r["rsi2"])
        if sma200 is None or mom is None or rsi2 is None:
            continue
        g = float(r["close"]) > sma200 and mom > 0
        t = rsi2 < RULES["rsi_trigger"]
        cs = confluences(sym, r, spy, br, reg, day)
        score = sum(1 for v in cs.values() if v)
        grade = grade_of(g, t, rsi2, score)
        if grade is None:
            continue
        tags = {
            "capvol": _bit((_num(r["vol_ratio"]) or 0.0) >= RULES["capvol_ratio"])
            if _num(r["vol_ratio"]) is not None
            else "NA",
            "div14": _bit(bool(r["div14"])),
            "gex_pos": _bit(None if reg.gex is None else reg.gex > 0),
            "gex_neg": _bit(reg.gex_neg),
            "iv_stress": _bit(reg.iv_stress),
            "opex_week": _bit(0 <= (opex - day).days <= 4),
            "opex_thu_fri": _bit(is_opex_thu_fri(day)),
            "dte_opex": (opex - day).days,
            "dow": day.strftime("%a"),
        }
        tags.update((greek_tags or {}).get(sym, {}))
        row = {
            "date": ds,
            "setup_id": f"TPC1-S-{day:%Y%m%d}-{sym}",
            "symbol": sym,
            "grade": grade,
            "score": score,
            "G": int(g),
            "T": int(t),
            **{k: _bit(v) for k, v in cs.items()},
            "rsi2": round(rsi2, 4),
            "sma200_dist": round(float(r["close"]) / sma200 - 1.0, 5),
            "mom12_1": round(mom, 5),
            "vix": reg.vix,
            "vix_ratio": round(reg.vix_ratio, 4) if reg.vix_ratio is not None else "NA",
            "vrp": round(reg.vrp, 3) if reg.vrp is not None else "NA",
            "rs63": _num(r["ret63"]),
            "breadth": round(br, 4) if br is not None else "NA",
            "sma50_dist": round(float(r["close"]) / float(r["sma50"]) - 1.0, 5)
            if _num(r["sma50"])
            else "NA",
            "atr14": _num(r["atr14"]),
            "vol_ratio": _num(r["vol_ratio"]),
            "close": float(r["close"]),
            "gex": reg.gex,
            **tags,
        }
        out.append(Setup(row, grade, score, rsi2))
    return out
