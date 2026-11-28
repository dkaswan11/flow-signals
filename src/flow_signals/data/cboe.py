"""Cboe public equity put/call ratio file. The CSV carries its own disclaimer."""

from __future__ import annotations

import io

import pandas as pd


def parse_equity_pc(text: str) -> pd.DataFrame:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("DATE,"))
    frame = pd.read_csv(io.StringIO("\n".join(lines[start:])))
    frame = frame.rename(
        columns={
            "DATE": "date",
            "CALL": "call_volume",
            "PUT": "put_volume",
            "TOTAL": "total_volume",
            "P/C Ratio": "pc_ratio",
        }
    )
    frame["date"] = pd.to_datetime(frame["date"], format="%m/%d/%Y").dt.strftime("%Y-%m-%d")
    for col in ("call_volume", "put_volume", "total_volume", "pc_ratio"):
        frame[col] = pd.to_numeric(frame[col].astype(str).str.replace(",", "", regex=False))
    return frame.dropna(subset=["pc_ratio"]).sort_values("date").reset_index(drop=True)
