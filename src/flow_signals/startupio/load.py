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
    if timeframe == "1D":
        return pd.to_datetime(raw, format="%Y-%m-%d")
    return pd.to_datetime(raw, utc=True).dt.tz_convert("America/New_York")


def load(symbol: str, timeframe: str, data_dir: Path = DATA_DIR) -> Export:
    frame = read_positional(data_dir / FILES[(symbol, timeframe)])
    frame["time"] = parse_time(frame["time"], timeframe)
    frame = frame.sort_values("time").reset_index(drop=True)
    if frame["time"].duplicated().any():
        raise ValueError(f"{symbol} {timeframe}: duplicate timestamps")
    frame["session"] = frame["time"].dt.strftime("%Y-%m-%d")
    return Export(symbol, timeframe, frame)
