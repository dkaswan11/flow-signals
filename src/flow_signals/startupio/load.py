"""Load a Startup.io TradingView export BY POSITION (28 columns; two headers read "X Bar 2 Up").

Column 18 is really X Bar 2 DOWN. Names below are unique and follow the author's mapping in
docs/STARTUPIO_CONTEXT.md: the position decides the meaning, never the header text.
"""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(os.environ.get("STARTUPIO_DATA", r"C:\Users\kaswa\dev\trading\data\startupio"))
COLUMNS = (
    "time",
    "open",
    "high",
    "low",
    "close",
    "cont_up",
    "cont_down",
    "up_triangle",
    "down_triangle",
    "up_square",
    "down_square",
    "down_circle",
    "up_circle",
    "overbought",
    "oversold",
    "xbar1_up",
    "xbar2_up",
    "xbar1_down",
    "xbar2_down",
    "dyn_support",
    "dyn_resistance",
    "white_bull",
    "white_bear",
    "volume",
    "flow_value",
    "pos_cross",
    "neg_cross",
    "flow_level",
)
FLAGS = (
    "cont_up",
    "cont_down",
    "up_triangle",
    "down_triangle",
    "up_square",
    "down_square",
    "down_circle",
    "up_circle",
    "overbought",
    "oversold",
    "xbar1_up",
    "xbar2_up",
    "xbar1_down",
    "xbar2_down",
    "white_bull",
    "white_bear",
    "pos_cross",
    "neg_cross",
)
NUMERIC = ("open", "high", "low", "close", "dyn_support", "dyn_resistance", "volume", "flow_value")
FILES = {
    ("SPY", "1D"): "BATS_SPY_1D.csv",
    ("QQQ", "1D"): "BATS_QQQ_1D.csv",
    ("IWM", "1D"): "BATS_IWM_1D.csv",
    ("BTC", "1D"): "COINBASE_BTCUSD_1D.csv",
    ("ETH", "1D"): "COINBASE_ETHUSD_1D.csv",
    ("SPY", "1H"): "BATS_SPY_1H.csv",
    ("QQQ", "1H"): "BATS_QQQ_1H.csv",
    ("IWM", "1H"): "BATS_IWM_1H.csv",
    ("BTC", "1H"): "COINBASE_BTCUSD_1H.csv",
    ("ETH", "1H"): "COINBASE_ETHUSD_1H.csv",
}
CRYPTO = frozenset({"BTC", "ETH"})


@dataclass(frozen=True)
class Export:
    symbol: str
    timeframe: str
    frame: pd.DataFrame


def read_positional(path: Path) -> pd.DataFrame:
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    header, body = rows[0], [r for r in rows[1:] if r]
    if len(header) != len(COLUMNS) or any(len(r) != len(COLUMNS) for r in body):
        raise ValueError(f"{path.name}: expected {len(COLUMNS)} columns by position")
    frame = pd.DataFrame(body, columns=list(COLUMNS))
    for col in NUMERIC:
        frame[col] = pd.to_numeric(frame[col].replace("", np.nan), errors="coerce")
    for col in (*FLAGS, "flow_level"):
        frame[col] = pd.to_numeric(frame[col].replace("", "0"), errors="coerce").fillna(0)
        frame[col] = frame[col].astype(np.int8)
    return frame


def parse_time(raw: pd.Series, timeframe: str) -> pd.Series:
    if raw.str.len().max() == 10:
        return pd.to_datetime(raw, format="%Y-%m-%d")
    return pd.to_datetime(raw, utc=True).dt.tz_convert("America/New_York")


STOCKS_DIR = DATA_DIR / "stocks"
TF_ALIASES = {
    "1W": ("1W", "W"),
    "1D": ("1D", "D"),
    "4H": ("4H", "240"),
    "1H": ("1H", "60", "60m"),
}


def stocks_ready(folder: Path = STOCKS_DIR) -> bool:
    return (folder / "READY.txt").exists()


def find_stock_file(ticker: str, timeframe: str, folder: Path = STOCKS_DIR) -> Path | None:
    """The export for ticker/timeframe, matched on '_<TICKER>' then a ', <tf>' or '_<tf>' tag."""

    if not stocks_ready(folder):
        raise FileNotFoundError(f"{folder / 'READY.txt'} missing: stock exports not ready")
    for p in sorted(folder.glob("*.csv")):
        stem = p.stem.upper().replace(", ", "_").replace(" ", "_")
        parts = stem.split("_")
        if ticker.upper() in parts and any(a.upper() in parts for a in TF_ALIASES[timeframe]):
            return p
    return None


def load_path(path: Path, symbol: str, timeframe: str) -> Export:
    frame = read_positional(path)
    frame["time"] = parse_time(frame["time"], timeframe)
    frame = frame.sort_values("time").reset_index(drop=True)
    if frame["time"].duplicated().any():
        raise ValueError(f"{symbol} {timeframe}: duplicate timestamps")
    frame["session"] = frame["time"].dt.strftime("%Y-%m-%d")
    return Export(symbol, timeframe, frame)


def load(symbol: str, timeframe: str, data_dir: Path = DATA_DIR) -> Export:
    if (symbol, timeframe) in FILES:
        return load_path(data_dir / FILES[(symbol, timeframe)], symbol, timeframe)
    path = find_stock_file(symbol, timeframe, data_dir / "stocks")
    if path is None:
        raise FileNotFoundError(f"no export for {symbol} {timeframe}")
    return load_path(path, symbol, timeframe)
