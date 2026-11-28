"""Point-in-time intraday features for the confluence playbooks (docs/CONFLUENCE.md).

Input: SPY regular-hours 1-minute bars with `ts` (tz-aware America/New_York bar start),
`open, high, low, close, volume` and `session` (YYYY-MM-DD). Output: one row per 5-minute
bar. A row is the state at the bar close `close_ts` and uses only 1-minute bars that start
before `close_ts`, plus earlier sessions. Pure functions; nothing reads files.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.features.flow import (
    CVD_SHORT_MINUTES,
    CVD_Z_SESSIONS,
    session_rolling_sum,
    signed_volume,
    slot_rvol,
    slot_zscore,
)
from flow_signals.features.profile import prior_session_profiles
from flow_signals.preregister import CONFLUENCE

OPEN_MINUTE = 9 * 60 + 30  # RTH opens 09:30 ET
ATR_PERIODS = 14  # spec: ATR5 over 14 five-minute bars


def prepare_1m(bars_1m: pd.DataFrame) -> pd.DataFrame:
    """Sorted copy with `mod`, minutes since 09:30 of each bar start."""

    out = bars_1m.sort_values("ts").reset_index(drop=True).copy()
    out["mod"] = (out["ts"].dt.hour * 60 + out["ts"].dt.minute - OPEN_MINUTE).astype(int)
    return out


def aggregate(bars_1m: pd.DataFrame, minutes: int) -> pd.DataFrame:
    """Aggregate prepared 1-minute bars to `minutes` bars aligned to the 09:30 open."""

    frame = bars_1m.assign(slot=bars_1m["mod"] // minutes)
    grouped = frame.groupby(["session", "slot"], sort=True)
    out = grouped.agg(
        ts=("ts", "first"),
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
        last_row=("mod", "idxmax"),
        first_mod=("mod", "first"),
    ).reset_index()
    # Bar start = open + slot * minutes, even if the first minute of the slot is missing.
    lag = out["first_mod"] - out["slot"] * minutes
    out["ts"] = out["ts"] - pd.to_timedelta(lag, unit="min")
    out = out.drop(columns=["first_mod"])
    out["close_ts"] = out["ts"] + pd.Timedelta(minutes=minutes)
    return out.sort_values("ts").reset_index(drop=True)


def session_vwap(bars_1m: pd.DataFrame) -> pd.DataFrame:
    """Cumulative session VWAP and the volume-weighted std of typical price at each minute."""

    tp = (bars_1m["high"] + bars_1m["low"] + bars_1m["close"]) / 3.0
    vol = bars_1m["volume"]
    session = bars_1m["session"]
    cv = vol.groupby(session, sort=False).cumsum()
    cpv = (vol * tp).groupby(session, sort=False).cumsum()
    cpv2 = (vol * tp * tp).groupby(session, sort=False).cumsum()
    vwap = (cpv / cv.where(cv > 0)).astype(float)
    var = (cpv2 / cv.where(cv > 0) - vwap * vwap).clip(lower=0.0)
    return pd.DataFrame({"vwap": vwap, "vwap_sd": np.sqrt(var)})


def opening_range(bars_1m: pd.DataFrame, orb_minutes: int) -> pd.DataFrame:
    first = bars_1m[bars_1m["mod"] < orb_minutes]
    orb = first.groupby("session").agg(orb_high=("high", "max"), orb_low=("low", "min"))
    orb["orb_mid"] = (orb["orb_high"] + orb["orb_low"]) / 2.0
    return orb.reset_index()


def prior_day_levels(bars_1m: pd.DataFrame) -> pd.DataFrame:
    """High, low and close of the previous session in the data, keyed by the next session."""

    day = bars_1m.groupby("session", sort=True).agg(
        pdh=("high", "max"), pdl=("low", "min"), pdc=("close", "last")
    )
    return day.shift(1).reset_index()


def atr(bars: pd.DataFrame, periods: int = ATR_PERIODS) -> pd.Series:
    """Simple mean of the last `periods` true ranges over a continuous bar series.

    The previous close is taken within the session only, so the first bar of a session
    uses its own high-low range and the overnight gap does not inflate ATR.
    """

    prev = bars.groupby("session", sort=False)["close"].shift(1)
    hl = bars["high"] - bars["low"]
    tr = pd.concat([hl, (bars["high"] - prev).abs(), (bars["low"] - prev).abs()], axis=1)
    return tr.max(axis=1).rolling(periods, min_periods=periods).mean()


def fractal_structure(high: np.ndarray, low: np.ndarray) -> list[str]:
    """Market structure known at the close of each bar from 3-bar fractal pivots.

    A pivot at bar j (strictly above / below both neighbours) is confirmed at the close of
    j + 1. With the last two confirmed swing highs and lows: HH and HL -> "up", LH and LL ->
    "down", anything else (including fewer than two of each) -> "range".
    """

    highs: list[float] = []
    lows: list[float] = []
    out: list[str] = []
    for m in range(len(high)):
        if m >= 2:
            if high[m - 1] > high[m - 2] and high[m - 1] > high[m]:
                highs.append(float(high[m - 1]))
            if low[m - 1] < low[m - 2] and low[m - 1] < low[m]:
                lows.append(float(low[m - 1]))
        out.append(_structure_label(highs, lows))
    return out


def _structure_label(highs: list[float], lows: list[float]) -> str:
    if len(highs) < 2 or len(lows) < 2:
        return "range"
    hh, hl = highs[-1] > highs[-2], lows[-1] > lows[-2]
    lh, ll = highs[-1] < highs[-2], lows[-1] < lows[-2]
    if hh and hl:
        return "up"
    if lh and ll:
        return "down"
    return "range"


def structure_asof(bars_1m: pd.DataFrame, bars_5m: pd.DataFrame, minutes: int) -> pd.Series:
    """Structure of the latest completed `minutes` bar at each 5-minute close."""

    big = aggregate(bars_1m, minutes)
    big["structure"] = fractal_structure(big["high"].to_numpy(), big["low"].to_numpy())
    left = bars_5m[["close_ts"]].reset_index()
    right = big[["close_ts", "structure"]].rename(columns={"close_ts": "known_ts"})
    merged = pd.merge_asof(
        left.sort_values("close_ts"),
        right.sort_values("known_ts"),
        left_on="close_ts",
        right_on="known_ts",
        direction="backward",
    ).set_index("index")
    return merged["structure"].reindex(bars_5m.index).fillna("range")


def _at_bar_close(per_minute: pd.Series, bars_5m: pd.DataFrame) -> np.ndarray:
    return per_minute.to_numpy()[bars_5m["last_row"].to_numpy()]


def _vwap_block(m1: pd.DataFrame, m5: pd.DataFrame, slope_bars: int) -> pd.DataFrame:
    vw = session_vwap(m1)
    vwap = pd.Series(_at_bar_close(vw["vwap"], m5), index=m5.index)
    sd = pd.Series(_at_bar_close(vw["vwap_sd"], m5), index=m5.index)
    z = (m5["close"] - vwap) / sd.where(sd > 0)
    slope = np.sign(vwap.groupby(m5["session"], sort=False).diff(slope_bars))
    return pd.DataFrame({"vwap": vwap, "vwap_sd": sd, "vwap_z": z, "vwap_slope": slope})


def _flow_block(m1: pd.DataFrame, m5: pd.DataFrame, params: Mapping[str, Any]) -> pd.DataFrame:
    sv = signed_volume(m1)
    out = pd.DataFrame(index=m5.index)
    for name, window in (("cvd15", CVD_SHORT_MINUTES), ("cvd30", int(params["cvd_minutes"]))):
        cvd = session_rolling_sum(sv, m1["session"], window)
        out[name] = _at_bar_close(cvd, m5)
        out[f"{name}_z"] = slot_zscore(out[name], m5["slot"], CVD_Z_SESSIONS)
    out["rvol"] = slot_rvol(m5["volume"], m5["slot"], int(params["rvol_sessions"]))
    return out


def vixy_returns(vixy_1m: pd.DataFrame | None, minutes: int) -> pd.DataFrame | None:
    """VIXY 5-minute close-to-close return within the session, keyed by bar start."""

    if vixy_1m is None or len(vixy_1m) == 0:
        return None
    v5 = aggregate(prepare_1m(vixy_1m), minutes)
    prev = v5.groupby("session", sort=False)["close"].shift(1)
    v5["vixy_ret"] = v5["close"] / prev - 1.0
    return v5[["session", "ts", "vixy_ret"]]


def build_features(
    bars_1m: pd.DataFrame,
    vixy_1m: pd.DataFrame | None = None,
    params: Mapping[str, Any] = CONFLUENCE,
    *,
    orb_minutes: int | None = None,
) -> pd.DataFrame:
    """One row per 5-minute bar with every confluence input known at its close."""

    m1 = prepare_1m(bars_1m)
    minutes = int(params["bar_minutes"])
    orb_len = int(orb_minutes if orb_minutes is not None else params["orb_minutes"])
    m5 = aggregate(m1, minutes)
    m5 = pd.concat([m5, _vwap_block(m1, m5, int(params["vwap_slope_bars"]))], axis=1)
    m5 = pd.concat([m5, _flow_block(m1, m5, params)], axis=1)
    m5["atr5"] = atr(m5)
    m5["structure"] = structure_asof(m1, m5, int(params["structure_minutes"]))
    m5 = m5.merge(opening_range(m1, orb_len), on="session", how="left")
    early = (m5["slot"] + 1) * minutes < orb_len
    m5.loc[early, ["orb_high", "orb_low", "orb_mid"]] = np.nan
    m5 = m5.merge(prior_day_levels(m1), on="session", how="left")
    m5 = m5.merge(prior_session_profiles(m1), on="session", how="left")
    vixy = vixy_returns(vixy_1m, minutes)
    m5["has_vixy"] = vixy is not None
    if vixy is None:
        m5["vixy_ret"] = np.nan
    else:
        m5 = m5.merge(vixy, on=["session", "ts"], how="left")
    return m5.drop(columns=["last_row"]).sort_values("ts").reset_index(drop=True)
