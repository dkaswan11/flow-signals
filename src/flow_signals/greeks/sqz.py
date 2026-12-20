"""SqueezeMetrics daily GEX (public DIX.csv, no account). Outage -> None (fail closed / NA)."""

from __future__ import annotations

import pandas as pd

from flow_signals.data.squeeze import parse_dix
from flow_signals.greeks.vol import GetText, http_text

DIX_URL = "https://squeezemetrics.com/monitor/static/DIX.csv"


def gex_series(get: GetText = http_text) -> pd.Series | None:
    try:
        frame = parse_dix(get(DIX_URL))
    except (OSError, ValueError, KeyError):
        return None
    if frame.empty:
        return None
    return pd.Series(frame["gex"].to_numpy(float), index=frame["date"].astype(str))


def prior_gex(series: pd.Series | None, day: str) -> float | None:
    """Prior-day GEX: the last value dated strictly before `day`."""

    if series is None:
        return None
    prior = series[series.index < day]
    return float(prior.iloc[-1]) if len(prior) else None
