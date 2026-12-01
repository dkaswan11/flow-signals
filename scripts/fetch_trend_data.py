"""Fetch free daily data for the monthly trend study (preregister_trend). Keyless, public.

- Yahoo chart API: daily adjusted closes (splits and dividends) for the 8 ETFs.
- US Treasury daily bill rates CSV, one file per year, 2005 onward.

Writes data/processed/trend_prices.parquet (date x symbol adjusted close) and
data/processed/tbill_13w.parquet (date, rate as a decimal). Raw responses cached in
data/raw/trend/ and data/raw/treasury/.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.request
from io import StringIO
from pathlib import Path

import pandas as pd

from flow_signals.preregister_trend import UNIVERSE

RAW = Path("data/raw/trend")
TREASURY_RAW = Path("data/raw/treasury")
OUT = Path("data/processed")
YAHOO = (
    "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?period1=0&period2={end}"
    "&interval=1d&events=div%2Csplit&includeAdjustedClose=true"
)
TREASURY = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{y}/all?type=daily_treasury_bill_rates"
    "&field_tdr_date_value={y}&page&_format=csv"
)
HEADERS = {"User-Agent": "Mozilla/5.0 (research-client)"}
FIRST_BILL_YEAR = 2005


def get(url: str, tries: int = 3) -> bytes:
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=60) as resp:
                return bytes(resp.read())
        except OSError:
            if attempt == tries - 1:
                raise
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("unreachable")


def adjusted_closes(payload: dict, sym: str) -> pd.Series:
    res = payload["chart"]["result"][0]
    dates = (
        pd.to_datetime(res["timestamp"], unit="s", utc=True)
        .tz_convert("America/New_York")
        .strftime("%Y-%m-%d")
    )
    adj = res["indicators"]["adjclose"][0]["adjclose"]
    s = pd.Series(adj, index=dates, name=sym, dtype=float).dropna()
    return s[~s.index.duplicated(keep="last")]


def fetch_prices() -> pd.DataFrame:
    RAW.mkdir(parents=True, exist_ok=True)
    end = int(time.time())
    cols = []
    for sym in UNIVERSE:
        path = RAW / f"{sym}.json"
        if not path.exists():
            path.write_bytes(get(YAHOO.format(sym=sym, end=end)))
            time.sleep(1)
        cols.append(adjusted_closes(json.loads(path.read_text(encoding="utf-8")), sym))
        print(sym, cols[-1].index[0], cols[-1].index[-1], len(cols[-1]), flush=True)
    return pd.concat(cols, axis=1).sort_index()


def fetch_bills(last_year: int) -> pd.DataFrame:
    TREASURY_RAW.mkdir(parents=True, exist_ok=True)
    parts = []
    for y in range(FIRST_BILL_YEAR, last_year + 1):
        path = TREASURY_RAW / f"bills_{y}.csv"
        if not path.exists() or y == last_year:
            path.write_bytes(get(TREASURY.format(y=y)))
            time.sleep(1)
        frame = pd.read_csv(StringIO(path.read_text(encoding="utf-8-sig")))
        col = "13 WEEKS COUPON EQUIVALENT"
        part = pd.DataFrame(
            {
                "date": pd.to_datetime(frame["Date"], format="%m/%d/%Y").dt.strftime("%Y-%m-%d"),
                "rate": pd.to_numeric(frame[col], errors="coerce") / 100.0,
            }
        ).dropna()
        parts.append(part)
        print("bills", y, len(part), flush=True)
    out = pd.concat(parts).drop_duplicates("date").sort_values("date")
    return out.reset_index(drop=True)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    prices = fetch_prices()
    prices.index.name = "date"
    prices.reset_index().to_parquet(OUT / "trend_prices.parquet", index=False)
    bills = fetch_bills(int(prices.index[-1][:4]))
    bills.to_parquet(OUT / "tbill_13w.parquet", index=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
