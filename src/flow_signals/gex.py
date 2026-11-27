"""Dealer gamma exposure from an option chain. Pure math, no I/O.

Formulas and the sign assumption are in docs/GEX.md. Standard sign: dealers are long
calls (+1) and short puts (-1). Dollar gamma is per +1% move in the underlying.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Literal
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from flow_signals.preregister import GEX_RULES

NY = ZoneInfo("America/New_York")
YEAR_S = 365.25 * 24 * 3600
Sign = Literal["standard", "inverted"]


@dataclass(frozen=True)
class ChainRow:
    expiration: str  # YYYY-MM-DD, PM-settled at 16:00 New York
    strike: float
    right: Literal["C", "P"]
    open_interest: float
    iv: float
    oi_date: str


@dataclass(frozen=True)
class GexLevels:
    as_of: str
    spot: float
    net_gex_usd_per_1pct: float
    flip_profile: float | None
    flip_cumstrike: float | None
    call_wall: float | None
    put_wall: float | None
    call_wall_raw_oi: float | None
    put_wall_raw_oi: float | None
    regime: Literal["pos", "neg", "unknown"]
    zero_dte_share: float
    n_contracts: int
    n_dropped: int
    oi_date: str
    sign_convention: str


def _arrays(rows: list[ChainRow], now: datetime, max_dte: int) -> tuple[pd.DataFrame, int]:
    """Live contracts as columns, with T in years to the 16:00 New York settlement."""
    floor = float(GEX_RULES["t_floor_minutes"]) * 60.0 / YEAR_S
    today = now.astimezone(NY).date()
    keep: list[tuple[float, float, float, float, float, bool, str]] = []
    dropped = 0
    for row in rows:
        expiry = date.fromisoformat(row.expiration)
        settle = datetime.combine(expiry, time(16, 0), tzinfo=NY)
        t_years = (settle - now).total_seconds() / YEAR_S
        dte = (expiry - today).days
        if t_years <= 0 or dte > max_dte or row.open_interest <= 0 or not 0.01 <= row.iv <= 3:
            dropped += 1
            continue
        sign = 1.0 if row.right == "C" else -1.0
        keep.append(
            (row.strike, max(t_years, floor), row.iv, row.open_interest, sign, dte == 0, row.right)
        )
    frame = pd.DataFrame(keep, columns=["strike", "t", "iv", "oi", "s", "zero_dte", "right"])
    return frame, dropped


def _gamma(spot: np.ndarray, frame: pd.DataFrame, rate: float, div: float) -> np.ndarray:
    """Black-Scholes gamma for every (spot, contract) pair: shape (len(spot), len(frame))."""
    s = np.asarray(spot, dtype=float)[:, None]
    k = frame["strike"].to_numpy(dtype=float)[None, :]
    t = frame["t"].to_numpy(dtype=float)[None, :]
    iv = frame["iv"].to_numpy(dtype=float)[None, :]
    vol_sqrt = iv * np.sqrt(t)
    d1 = (np.log(s / k) + (rate - div + 0.5 * iv * iv) * t) / vol_sqrt
    pdf = np.exp(-0.5 * d1 * d1) / np.sqrt(2.0 * np.pi)
    return np.exp(-div * t) * pdf / (s * vol_sqrt)


def _dollar(
    spot: np.ndarray, frame: pd.DataFrame, rate: float, div: float, sign: Sign
) -> np.ndarray:
    flip = 1.0 if sign == "standard" else -1.0
    s = np.asarray(spot, dtype=float)[:, None]
    weight = (frame["s"] * frame["oi"]).to_numpy(dtype=float)[None, :] * 100.0 * flip
    return weight * _gamma(spot, frame, rate, div) * s * s * 0.01


def per_strike_table(
    rows: list[ChainRow],
    spot: float,
    now: datetime,
    rate: float,
    div: float,
    sign: Sign = "standard",
    max_dte: int = int(GEX_RULES["max_dte"]),
) -> pd.DataFrame:
    frame, _ = _arrays(rows, now, max_dte)
    if frame.empty:
        return pd.DataFrame(
            columns=["strike", "call_gex", "put_gex", "net_gex", "call_oi", "put_oi"]
        )
    frame = frame.assign(gex=_dollar(np.array([spot]), frame, rate, div, sign)[0])
    calls = frame[frame["right"] == "C"].groupby("strike")[["gex", "oi"]].sum()
    puts = frame[frame["right"] == "P"].groupby("strike")[["gex", "oi"]].sum()
    out = pd.DataFrame(index=sorted(set(frame["strike"])))
    out["call_gex"] = calls["gex"]
    out["put_gex"] = puts["gex"]
    out["call_oi"] = calls["oi"]
    out["put_oi"] = puts["oi"]
    out = out.fillna(0.0)
    out["net_gex"] = out["call_gex"] + out["put_gex"]
    return out.rename_axis("strike").reset_index()


def gamma_profile(
    rows: list[ChainRow],
    spot: float,
    now: datetime,
    rate: float,
    div: float,
    sign: Sign = "standard",
    grid_pct: float = float(GEX_RULES["profile_grid_pct"]),
    step_pct: float = float(GEX_RULES["profile_step_pct"]),
    max_dte: int = int(GEX_RULES["max_dte"]),
) -> pd.DataFrame:
    """Net GEX at hypothetical spots; IV and T are held fixed (sticky strike)."""
    frame, _ = _arrays(rows, now, max_dte)
    steps = int(round(grid_pct / step_pct))
    grid = spot * (1.0 + step_pct * np.arange(-steps, steps + 1))
    if frame.empty:
        return pd.DataFrame({"spot": grid, "net_gex": np.zeros_like(grid)})
    return pd.DataFrame(
        {"spot": grid, "net_gex": _dollar(grid, frame, rate, div, sign).sum(axis=1)}
    )


def _nearest_crossing(x: np.ndarray, y: np.ndarray, target: float) -> float | None:
    """Linear-interpolated zero crossing of y(x) nearest to target, or None."""
    crossings: list[float] = []
    for i in range(len(x) - 1):
        a, b = y[i], y[i + 1]
        if a == 0:
            crossings.append(float(x[i]))
        elif a * b < 0:
            crossings.append(float(x[i] - a * (x[i + 1] - x[i]) / (b - a)))
    if not crossings:
        return None
    return min(crossings, key=lambda c: abs(c - target))


def _wall(table: pd.DataFrame, column: str, spot: float, *, largest: bool) -> float | None:
    band = float(GEX_RULES["wall_band_pct"])
    near = table[(table["strike"] >= spot * (1 - band)) & (table["strike"] <= spot * (1 + band))]
    near = near[near[column] != 0]
    if near.empty:
        return None
    idx = near[column].idxmax() if largest else near[column].idxmin()
    return float(near.loc[idx, "strike"])


def levels(
    rows: list[ChainRow],
    spot: float,
    now: datetime,
    rate: float,
    div: float,
    sign: Sign = "standard",
    max_dte: int = int(GEX_RULES["max_dte"]),
) -> GexLevels:
    frame, dropped = _arrays(rows, now, max_dte)
    table = per_strike_table(rows, spot, now, rate, div, sign, max_dte)
    profile = gamma_profile(rows, spot, now, rate, div, sign, max_dte=max_dte)
    net = float(table["net_gex"].sum()) if not table.empty else 0.0
    zero_share = 0.0
    if not frame.empty:
        each = np.abs(_dollar(np.array([spot]), frame, rate, div, sign)[0])
        total = float(each.sum())
        zero_share = float(each[frame["zero_dte"].to_numpy()].sum() / total) if total else 0.0
    cum = table.sort_values("strike")
    flip_b = (
        _nearest_crossing(cum["strike"].to_numpy(), cum["net_gex"].cumsum().to_numpy(), spot)
        if not cum.empty
        else None
    )
    regime: Literal["pos", "neg", "unknown"] = "unknown"
    if net > 0:
        regime = "pos"
    elif net < 0:
        regime = "neg"
    # Walls follow the dealer sign: under "inverted" the largest call gamma is the most negative.
    standard = sign == "standard"
    return GexLevels(
        as_of=now.isoformat(),
        spot=spot,
        net_gex_usd_per_1pct=net,
        flip_profile=_nearest_crossing(
            profile["spot"].to_numpy(), profile["net_gex"].to_numpy(), spot
        ),
        flip_cumstrike=flip_b,
        call_wall=_wall(table, "call_gex", spot, largest=standard) if not table.empty else None,
        put_wall=_wall(table, "put_gex", spot, largest=not standard) if not table.empty else None,
        call_wall_raw_oi=_wall(table, "call_oi", spot, largest=True) if not table.empty else None,
        put_wall_raw_oi=_wall(table, "put_oi", spot, largest=True) if not table.empty else None,
        regime=regime,
        zero_dte_share=zero_share,
        n_contracts=int(len(frame)),
        n_dropped=dropped,
        oi_date=rows[0].oi_date if rows else "",
        sign_convention=sign,
    )
