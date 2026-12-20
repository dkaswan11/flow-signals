"""Download Binance USD-M perp 1-minute klines for the ADR study (public, keyless).

Source: data.binance.vision monthly zips, checked against Binance's published SHA-256.
Resumable: a zip already on disk with a matching checksum is not fetched again.
Writes data/processed/adr_{symbol}_1m.parquet (ts in epoch ms UTC, OHLCV, taker buy volume).

    python scripts/fetch_adr_klines.py [--symbol BTCUSDT] [--minutes 9]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

from flow_signals.preregister_adr import DATA, SYMBOLS

RAW = Path("data/raw/adr")
OUT = Path("data/processed")
BASE = "https://data.binance.vision/data/futures/um/monthly/klines/{sym}/1m/{name}"
COLS = [
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_volume",
    "count",
    "taker_buy_volume",
    "taker_buy_quote",
    "ignore",
]
HEADERS = {"User-Agent": "research-client/1.0"}


def months(first: str, last: str) -> list[str]:
    return [p.strftime("%Y-%m") for p in pd.period_range(first, last, freq="M")]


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


def fetch_month(sym: str, month: str) -> Path:
    name = f"{sym}-1m-{month}.zip"
    path = RAW / sym / name
    url = BASE.format(sym=sym, name=name)
    want = get(url + ".CHECKSUM").decode().split()[0].lower()
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == want:
        return path
    blob = get(url)
    got = hashlib.sha256(blob).hexdigest()
    if got != want:
        raise ValueError(f"checksum mismatch for {name}: {got} != {want}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)
    return path


def parse_zip(path: Path) -> pd.DataFrame:
    with zipfile.ZipFile(path) as zf:
        raw = zf.read(zf.namelist()[0])
    first = raw[:20].decode(errors="ignore")
    header = 0 if first.startswith("open_time") else None
    frame = pd.read_csv(io.BytesIO(raw), header=header, names=COLS if header is None else None)
    frame.columns = COLS
    ts = pd.to_numeric(frame["open_time"]).astype("int64")
    if int(ts.iloc[0]) > 10**14:  # microseconds
        ts = ts // 1000
    out = pd.DataFrame({"ts": ts})
    for col in ("open", "high", "low", "close", "volume", "taker_buy_volume"):
        out[col] = pd.to_numeric(frame[col], errors="coerce").astype("float64")
    return out


def build(sym: str, deadline: float) -> bool:
    parts = []
    for month in months(DATA["first_month"], DATA["last_month"]):
        if time.monotonic() > deadline:
            print(f"{sym}: time budget reached at {month}; rerun to resume", flush=True)
            return False
        parts.append(parse_zip(fetch_month(sym, month)))
        print(f"{sym} {month} ok", flush=True)
    frame = pd.concat(parts, ignore_index=True)
    frame = frame.dropna().drop_duplicates("ts").sort_values("ts").reset_index(drop=True)
    OUT.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(OUT / f"adr_{sym.lower()}_1m.parquet", index=False)
    print(f"{sym}: {len(frame)} bars written", flush=True)
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", choices=SYMBOLS)
    ap.add_argument("--minutes", type=float, default=9.0)
    args = ap.parse_args(argv)
    deadline = time.monotonic() + 60 * args.minutes
    done = all(build(s, deadline) for s in ([args.symbol] if args.symbol else SYMBOLS))
    return 0 if done else 3


if __name__ == "__main__":
    sys.exit(main())
