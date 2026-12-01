"""Fetch CBOE PUT and BXM daily index history (public CSV, keyless) and, for the pre-2005
context window only, FRED's keyless DTB3 3-month bill series.

Writes data/processed/cboe_premium.parquet (date, PUT, BXM) and, if FRED answers,
data/processed/tbill_dtb3.parquet (date, rate as a decimal).
"""

from __future__ import annotations

import sys
import time
import urllib.request
from io import StringIO
from pathlib import Path

import pandas as pd

from flow_signals.preregister_cboe import INDICES, SOURCE

RAW = Path("data/raw/cboe")
OUT = Path("data/processed")
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTB3"
HEADERS = {"User-Agent": "Mozilla/5.0 (research-client)"}


def get(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return bytes(resp.read())


def parse_index(text: str, sym: str) -> pd.Series:
    frame = pd.read_csv(StringIO(text))
    frame.columns = [c.strip().upper() for c in frame.columns]
    value_col = (
        sym
        if sym in frame.columns
        else ("CLOSE" if "CLOSE" in frame.columns else frame.columns[-1])
    )
    dates = pd.to_datetime(frame["DATE"], format="mixed").dt.strftime("%Y-%m-%d")
    s = pd.Series(
        pd.to_numeric(frame[value_col], errors="coerce").to_numpy(), index=dates, name=sym
    ).dropna()
    return s[s > 0][~s.index.duplicated(keep="last")].sort_index()


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    cols = []
    for sym in INDICES:
        path = RAW / f"{sym}_History.csv"
        if not path.exists():
            path.write_bytes(get(SOURCE.format(sym=sym)))
            time.sleep(1)
        s = parse_index(path.read_text(encoding="utf-8-sig"), sym)
        print(sym, s.index[0], s.index[-1], len(s), flush=True)
        cols.append(s)
    out = pd.concat(cols, axis=1).dropna().sort_index()
    out.index.name = "date"
    out.reset_index().to_parquet(OUT / "cboe_premium.parquet", index=False)
    try:
        text = get(FRED, timeout=30).decode("utf-8")
        fred = pd.read_csv(StringIO(text))
        fred.columns = ["date", "rate"]
        fred["rate"] = pd.to_numeric(fred["rate"], errors="coerce") / 100.0
        fred.dropna().to_parquet(OUT / "tbill_dtb3.parquet", index=False)
        print("DTB3", fred["date"].iloc[0], fred["date"].iloc[-1], flush=True)
    except OSError as exc:  # context-only input; the GO bar uses Treasury 2005+ bills
        print(f"DTB3 unavailable ({exc}); context will use raw returns", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
