"""Keyless regime inputs: FRED VIX (VIXCLS), VIX3M (VXVCLS) and the 3-month bill (DGS3MO),
SPY realized volatility, VRP and trailing percentiles. Any outage returns None so callers
fail closed (VPS-1 gates) or log NA (TPC-1 tags)."""

from __future__ import annotations

import io
import math
import urllib.request
from collections.abc import Callable

import numpy as np
import pandas as pd

FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"
GetText = Callable[[str], str]


def http_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "research-client/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def parse_fred(text: str) -> pd.Series:
    frame = pd.read_csv(io.StringIO(text))
    frame.columns = ["date", "value"]
    frame["value"] = pd.to_numeric(frame["value"], errors="coerce")
    frame = frame.dropna()
    return pd.Series(frame["value"].to_numpy(float), index=frame["date"].astype(str)).sort_index()


def fred(series: str, get: GetText = http_text) -> pd.Series | None:
    try:
        out = parse_fred(get(FRED.format(series=series)))
    except (OSError, ValueError, KeyError):
        return None
    return out if len(out) else None


def last_before(s: pd.Series | None, day: str) -> float | None:
    """The last value dated strictly before `day` (no look-ahead)."""

    if s is None:
        return None
    prior = s[s.index < day]
    return float(prior.iloc[-1]) if len(prior) else None


def realized_vol(closes: pd.Series, window: int = 20) -> float | None:
    """Close-to-close realized vol, annualized, in vol points (x100)."""

    r = np.log(closes.astype(float)).diff().dropna()
    if len(r) < window:
        return None
    return float(r.iloc[-window:].std(ddof=1) * math.sqrt(252) * 100.0)


def percentile_rank(history: pd.Series, value: float, window: int = 252) -> float | None:
    """Share of the last `window` observations at or below `value`."""

    h = history.dropna().iloc[-window:]
    if len(h) < window // 2:
        return None
    return float((h <= value).mean())


def vrp(vix: float | None, rv20: float | None) -> float | None:
    return None if vix is None or rv20 is None else vix - rv20
