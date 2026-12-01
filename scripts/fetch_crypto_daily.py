"""Binance spot daily klines for the crypto TSMOM study (public, keyless, SHA-256 checked).

Writes data/processed/crypto_tsmom_1d.parquet: date (UTC), symbol, close.
"""

from __future__ import annotations

import hashlib
import io
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

from flow_signals.preregister_crypto_tsmom import ASSETS, DATA

RAW = Path("data/raw/crypto_tsmom")
OUT = Path("data/processed/crypto_tsmom_1d.parquet")
BASE = "https://data.binance.vision/data/spot/monthly/klines/{sym}/1d/{sym}-1d-{month}.zip"
HEADERS = {"User-Agent": "research-client/1.0"}


def get(url: str) -> bytes:
    for attempt in range(3):
        try:
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=HEADERS), timeout=60
            ) as resp:
                return bytes(resp.read())
        except OSError:
            if attempt == 2:
                raise
            time.sleep(5)
    raise RuntimeError("unreachable")


def month_frame(sym: str, month: str) -> pd.DataFrame:
    url = BASE.format(sym=sym, month=month)
    path = RAW / f"{sym}-{month}.zip"
    want = get(url + ".CHECKSUM").decode().split()[0].lower()
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != want:
        blob = get(url)
        if hashlib.sha256(blob).hexdigest() != want:
            raise ValueError(f"checksum mismatch {sym} {month}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(blob)
    with zipfile.ZipFile(path) as zf:
        raw = zf.read(zf.namelist()[0])
    header = 0 if raw[:9].startswith(b"open_time") else None
    frame = pd.read_csv(io.BytesIO(raw), header=header)
    ts = pd.to_numeric(frame.iloc[:, 0]).astype("int64")
    ts = ts.where(ts < 10**14, ts // 1000)
    return pd.DataFrame(
        {
            "date": pd.to_datetime(ts, unit="ms", utc=True).dt.strftime("%Y-%m-%d"),
            "symbol": sym,
            "close": pd.to_numeric(frame.iloc[:, 4], errors="coerce"),
        }
    )


def main() -> int:
    months = [
        p.strftime("%Y-%m")
        for p in pd.period_range(DATA["first_month"], DATA["last_month"], freq="M")
    ]
    parts = []
    for sym in ASSETS:
        for month in months:
            try:
                parts.append(month_frame(sym, month))
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    print(f"{sym} {month}: not listed", flush=True)
                    continue
                raise
        print(sym, "done", flush=True)
    out = (
        pd.concat(parts)
        .dropna()
        .drop_duplicates(["date", "symbol"])
        .sort_values(["symbol", "date"])
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT, index=False)
    print(out.groupby("symbol")["date"].agg(["min", "max", "count"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
