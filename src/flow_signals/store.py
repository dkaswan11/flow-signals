"""Read and write bar panels as Parquet. The catalog of runs is SQLite."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

BAR_COLUMNS = (
    "symbol",
    "venue",
    "ts",
    "timeframe",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "taker_buy_volume",
)


def write_bars(frame: pd.DataFrame, path: Path) -> None:
    missing = [col for col in BAR_COLUMNS if col not in frame.columns]
    if missing:
        raise ValueError(f"bars missing {missing}")
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.loc[:, list(BAR_COLUMNS)].to_parquet(path, index=False)


def read_bars(path: Path) -> pd.DataFrame:
    frame = pd.read_parquet(path)
    missing = [col for col in BAR_COLUMNS if col not in frame.columns]
    if missing:
        raise ValueError(f"bars missing {missing}")
    return frame
