"""SqueezeMetrics DIX.csv: one daily SPX GEX number (their method, not ours).

Source: https://squeezemetrics.com/monitor/static/DIX.csv (public, no account).
The value for date d is computed from that day's close, so it can only act on d+1.
"""

from __future__ import annotations

import io

import pandas as pd


def parse_dix(text: str) -> pd.DataFrame:
    frame = pd.read_csv(io.StringIO(text))
    expected = {"date", "price", "dix", "gex"}
    missing = expected - set(frame.columns)
    if missing:
        raise ValueError(f"DIX.csv is missing columns {sorted(missing)}")
    frame = frame.rename(columns={"price": "spx_close"})
    frame["date"] = pd.to_datetime(frame["date"]).dt.strftime("%Y-%m-%d")
    for col in ("spx_close", "dix", "gex"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame = frame.dropna(subset=["gex"]).drop_duplicates("date", keep="last")
    return frame.sort_values("date").reset_index(drop=True)[["date", "spx_close", "dix", "gex"]]
