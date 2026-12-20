"""TPC-1 v1.1 logged-only option tags. They never change a grade, a size or a trade.

Per setup symbol (from the Alpaca indicative chain, own BSM IVs from mids, unusable quotes
excluded): skew, rr25, pcr_proxy, atm_iv and ivr. From the SPY dealer-gamma profile (QQQ uses
its own): above_flip and dist_put_wall_atr. Any outage or thin chain writes NA.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pandas as pd

from flow_signals.greeks import gex
from flow_signals.greeks.chain import Contract

NA = "NA"
TAG_COLS = (
    "above_flip",
    "dist_put_wall_atr",
    "ivr",
    "skew",
    "skew_rank",
    "rr25",
    "pcr_proxy",
    "atm_iv",
    "greek_quality_flag",
)
SKEW_DTE = (10, 60)
TARGET_DTE = 30
RR_DELTA = 0.25
RR_TOL = 0.10
IVR_MIN_DAYS = 252


@dataclass(frozen=True)
class ChainData:
    spot: float
    contracts: list[Contract]
    snapshots: dict[str, Any]
    profile: gex.Profile | None = None
    notes: tuple[str, ...] = field(default=())


FetchChain = Callable[[str, bool], ChainData | None]


def _in_dte(c: Contract, today: date, lo: int, hi: int) -> bool:
    return lo <= (c.expiry - today).days <= hi


def _mean(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def skew(contracts: list[Contract], spot: float, today: date) -> float | None:
    """IV(OTM puts, K/S 0.80-0.95) - IV(ATM calls, K/S 0.95-1.05), 10-60 DTE, usable quotes."""

    pool = [c for c in contracts if c.usable and c.iv and _in_dte(c, today, *SKEW_DTE)]
    puts = [c.iv for c in pool if c.cp == "P" and 0.80 <= c.strike / spot <= 0.95]
    calls = [c.iv for c in pool if c.cp == "C" and 0.95 <= c.strike / spot <= 1.05]
    p, k = _mean(puts), _mean(calls)
    return None if p is None or k is None else p - k


def target_expiry(contracts: list[Contract], today: date) -> date | None:
    exps = {c.expiry for c in contracts if _in_dte(c, today, *SKEW_DTE)}
    return min(exps, key=lambda e: abs((e - today).days - TARGET_DTE)) if exps else None


def rr25(contracts: list[Contract], today: date) -> float | None:
    """IV(25-delta call) - IV(25-delta put) at the expiry nearest 30 DTE (own deltas)."""

    exp = target_expiry([c for c in contracts if c.usable], today)
    pool = [c for c in contracts if c.usable and c.expiry == exp and c.delta is not None]
    calls = [c for c in pool if c.cp == "C"]
    puts = [c for c in pool if c.cp == "P"]
    if not calls or not puts:
        return None
    call = min(calls, key=lambda c: abs(c.delta - RR_DELTA))
    put = min(puts, key=lambda c: abs(c.delta + RR_DELTA))
    if abs(call.delta - RR_DELTA) > RR_TOL or abs(put.delta + RR_DELTA) > RR_TOL:
        return None
    return float(call.iv) - float(put.iv)


def atm_iv(contracts: list[Contract], spot: float, today: date) -> float | None:
    exp = target_expiry([c for c in contracts if c.usable], today)
    pool = [c for c in contracts if c.usable and c.expiry == exp and c.iv]
    if not pool:
        return None
    k = min({c.strike for c in pool}, key=lambda s: abs(s - spot))
    return _mean([float(c.iv) for c in pool if c.strike == k])


def pcr_proxy(snapshots: dict[str, Any], contracts: list[Contract]) -> float | None:
    """Put volume / call volume over the fetched chain (snapshot daily bars)."""

    cp = {c.symbol: c.cp for c in contracts}
    vol = {"P": 0.0, "C": 0.0}
    for sym, snap in snapshots.items():
        side = cp.get(sym)
        if side:
            vol[side] += float((snap.get("dailyBar") or {}).get("v") or 0.0)
    return vol["P"] / vol["C"] if vol["C"] > 0 else None


def iv_rank(history: pd.Series, value: float | None) -> float | None:
    """Share of the prior IVR_MIN_DAYS archived ATM IVs at or below today's (NA until then)."""

    h = history.dropna()
    if value is None or len(h) < IVR_MIN_DAYS:
        return None
    return float((h.iloc[-IVR_MIN_DAYS:] <= value).mean())


def _fmt(x: float | None, nd: int = 4) -> Any:
    return NA if x is None else round(float(x), nd)


def quality(data: ChainData | None, today: date) -> str:
    if data is None:
        return "NA: chain unavailable"
    window = [c for c in data.contracts if _in_dte(c, today, *SKEW_DTE)]
    if not window:
        return "NA: no contracts 10-60 DTE"
    usable = sum(1 for c in window if c.usable)
    flags: dict[str, int] = {}
    for c in window:
        for f in c.flags:
            flags[f] = flags.get(f, 0) + 1
    worst = ",".join(f"{k}={v}" for k, v in sorted(flags.items()))
    return f"usable {usable}/{len(window)}" + (f" ({worst})" if worst else "")


def gamma_tags(prof: gex.Profile | None, spot: float | None, atr: float | None) -> dict[str, Any]:
    if prof is None or spot is None:
        return {"above_flip": NA, "dist_put_wall_atr": NA}
    above = NA if prof.flip is None else int(spot > prof.flip)
    dist = NA if prof.put_wall is None or not atr else round((spot - prof.put_wall) / atr, 3)
    return {"above_flip": above, "dist_put_wall_atr": dist}


def tags_for(
    data: ChainData | None,
    today: date,
    iv_history: pd.Series,
    gamma_ref: ChainData | None,
    atr: float | None,
) -> dict[str, Any]:
    out: dict[str, Any] = {k: NA for k in TAG_COLS}
    out["greek_quality_flag"] = quality(data, today)
    out.update(
        gamma_tags(
            gamma_ref.profile if gamma_ref else None, gamma_ref.spot if gamma_ref else None, atr
        )
    )
    if data is None:
        return out
    iv = atm_iv(data.contracts, data.spot, today)
    out.update(
        skew=_fmt(skew(data.contracts, data.spot, today)),
        rr25=_fmt(rr25(data.contracts, today)),
        pcr_proxy=_fmt(pcr_proxy(data.snapshots, data.contracts), 3),
        atm_iv=_fmt(iv),
        ivr=_fmt(iv_rank(iv_history, iv), 3),
    )
    return out


def add_skew_rank(tags: dict[str, dict[str, Any]]) -> None:
    """Percentile of each symbol's skew among today's symbols with a skew (1 = steepest)."""

    have = {s: float(t["skew"]) for s, t in tags.items() if t.get("skew") not in (None, NA)}
    for sym, t in tags.items():
        if sym in have and len(have) > 1:
            t["skew_rank"] = round(sum(v <= have[sym] for v in have.values()) / len(have), 3)
        else:
            t["skew_rank"] = NA
