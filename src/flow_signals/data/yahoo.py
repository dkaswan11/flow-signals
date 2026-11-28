"""Yahoo chart payloads, research use only. See docs/DATA_SOURCES.md."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _ny_date(epoch: pd.Series) -> pd.Series:
    ts = pd.to_datetime(epoch, unit="s", utc=True).dt.tz_convert("America/New_York")
    return ts.dt.strftime("%Y-%m-%d")


def bars_from_chart(payload: dict[str, Any], symbol: str) -> pd.DataFrame:
    """Split-adjusted opens plus a total-return path that adds cash dividends."""

    result = payload["chart"]["result"][0]
    quote = result["indicators"]["quote"][0]
    frame = pd.DataFrame(
        {
            "symbol": symbol,
            "venue": "yahoo_chart",
            "date": _ny_date(pd.Series(result["timestamp"])),
            "timeframe": "1d",
            "open": quote["open"],
            "high": quote["high"],
            "low": quote["low"],
            "close": quote["close"],
            "volume": quote["volume"],
        }
    )
    frame = frame.dropna(subset=["open", "close"])
    frame = frame[frame["open"] > 0].drop_duplicates("date").sort_values("date")
    dividends = result.get("events", {}).get("dividends", {})
    cash: dict[str, float] = {}
    for item in dividends.values():
        day = _ny_date(pd.Series([item["date"]])).iloc[0]
        cash[day] = cash.get(day, 0.0) + float(item["amount"])
    opens = frame["open"].to_numpy(dtype=float)
    dates = frame["date"].tolist()
    tr = np.zeros(len(frame), dtype=float)
    tr[0] = opens[0]
    for i in range(len(frame) - 1):
        div = cash.get(dates[i + 1], 0.0)
        tr[i + 1] = tr[i] * ((opens[i + 1] + div) / opens[i])
    frame = frame.copy()
    frame["tr_open"] = tr
    frame["ts"] = frame["date"] + "T14:30:00Z"
    frame["taker_buy_volume"] = np.nan
    return frame.reset_index(drop=True)
