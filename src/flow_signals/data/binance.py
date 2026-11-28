"""Parse Binance public kline and aggTrade archives. No network calls."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

KLINE_COLUMNS = [
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_volume",
    "count",
    "taker_buy_base",
    "taker_buy_quote",
    "ignore",
]


def epoch_to_utc(values: pd.Series) -> pd.Series:
    """Binance switched some 2026 archives from milliseconds to microseconds."""

    raw = pd.to_numeric(values, errors="raise").astype("int64")
    sample = int(raw.iloc[0]) if len(raw) else 0
    if sample > 10**14:
        unit = "us"
    elif sample > 10**11:
        unit = "ms"
    else:
        unit = "s"
    return pd.to_datetime(raw, unit=unit, utc=True)


def kline_frame(frame: pd.DataFrame, symbol: str, timeframe: str) -> pd.DataFrame:
    out = pd.DataFrame(
        {
            "symbol": symbol,
            "venue": "binance_spot",
            "ts": epoch_to_utc(frame["open_time"]).dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "timeframe": timeframe,
            "open": pd.to_numeric(frame["open"], errors="coerce"),
            "high": pd.to_numeric(frame["high"], errors="coerce"),
            "low": pd.to_numeric(frame["low"], errors="coerce"),
            "close": pd.to_numeric(frame["close"], errors="coerce"),
            "volume": pd.to_numeric(frame["volume"], errors="coerce"),
            "taker_buy_volume": pd.to_numeric(frame["taker_buy_base"], errors="coerce"),
        }
    )
    out = out.dropna(subset=["open", "high", "low", "close", "volume"])
    out = out[out["open"] > 0]
    return out.drop_duplicates("ts").sort_values("ts").reset_index(drop=True)


def read_kline_zip(path: Path, symbol: str, timeframe: str) -> pd.DataFrame:
    raw = pd.read_csv(path, header=None, names=KLINE_COLUMNS)
    return kline_frame(raw, symbol, timeframe)


def minute_bars_from_prints(
    timestamps: pd.Series,
    price: pd.Series,
    qty: pd.Series,
    buyer_is_maker: pd.Series,
    *,
    prior_large_qty: pd.Series | None = None,
) -> pd.DataFrame:
    """Aggregate prints to one-minute bars.

    `prior_large_qty` is aligned to each print and is the size threshold known
    before that print's UTC date (the previous day's quantile). Prints on a
    day with no prior threshold are not large.
    """

    ts = epoch_to_utc(timestamps)
    frame = pd.DataFrame(
        {
            "ts": ts,
            "price": pd.to_numeric(price, errors="coerce"),
            "qty": pd.to_numeric(qty, errors="coerce"),
            "sell_aggr": buyer_is_maker.astype(str).str.lower().isin(["true", "1"]),
        }
    )
    frame = frame.dropna(subset=["price", "qty"])
    frame = frame[(frame["price"] > 0) & (frame["qty"] > 0)]
    if prior_large_qty is None:
        frame["large"] = False
    else:
        threshold = pd.to_numeric(prior_large_qty, errors="coerce").to_numpy()
        frame["large"] = np.isfinite(threshold) & (frame["qty"].to_numpy() > threshold)
    frame["minute"] = frame["ts"].dt.floor("min")
    frame["buy_qty"] = np.where(frame["sell_aggr"], 0.0, frame["qty"])
    frame["sell_qty"] = np.where(frame["sell_aggr"], frame["qty"], 0.0)
    frame["large_buy_qty"] = np.where(frame["large"] & ~frame["sell_aggr"], frame["qty"], 0.0)
    frame["large_sell_qty"] = np.where(frame["large"] & frame["sell_aggr"], frame["qty"], 0.0)
    grouped = frame.groupby("minute", sort=True)
    bars = grouped.agg(
        open=("price", "first"),
        high=("price", "max"),
        low=("price", "min"),
        close=("price", "last"),
        volume=("qty", "sum"),
        taker_buy_volume=("buy_qty", "sum"),
        large_buy_qty=("large_buy_qty", "sum"),
        large_sell_qty=("large_sell_qty", "sum"),
        n_prints=("qty", "size"),
    )
    bars = bars.reset_index().rename(columns={"minute": "ts"})
    bars["ts"] = bars["ts"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return bars


def prior_day_size_threshold(timestamps: pd.Series, qty: pd.Series, quantile: float) -> pd.Series:
    """Map each print to the previous UTC day's size quantile. NaN on day one."""

    ts = epoch_to_utc(timestamps)
    day = ts.dt.strftime("%Y-%m-%d")
    daily = qty.groupby(day).quantile(quantile)
    prior = daily.shift(1)
    return day.map(prior).astype(float)
