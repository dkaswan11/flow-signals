"""Binance USD-M funding, perp 1d and spot 1d monthly files for the carry_1d trial.

Public data.binance.vision bucket, no account. Raw zips go to data/raw/carry/<kind>/;
the joined daily table goes to data/processed/carry_1d.parquet with one row per
(symbol, UTC date): spot_close, perp_close, funding (sum of the rates settled in
(date 00:00, date+1 00:00] UTC, i.e. what a position held through that day receives).
"""

from __future__ import annotations

import io
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

from flow_signals.preregister import CARRY

BASE = "https://data.binance.vision/data"
URLS = {
    "funding": BASE + "/futures/um/monthly/fundingRate/{s}/{s}-fundingRate-{m}.zip",
    "perp": BASE + "/futures/um/monthly/klines/{s}/1d/{s}-1d-{m}.zip",
    "spot": BASE + "/spot/monthly/klines/{s}/1d/{s}-1d-{m}.zip",
}
RAW = Path("data/raw/carry")
OUT = Path("data/processed/carry_1d.parquet")
LAST_MONTH = "2026-10"  # last complete month published as a monthly file


def months(first: str, last: str) -> list[str]:
    return [p.strftime("%Y-%m") for p in pd.period_range(first, last, freq="M")]


def fetch(kind: str, symbol: str, month: str) -> bytes | None:
    path = RAW / kind / f"{symbol}-{month}.zip"
    if path.exists():
        return path.read_bytes()
    url = URLS[kind].format(s=symbol, m=month)
    try:
        with urllib.request.urlopen(url, timeout=60) as resp:
            blob = resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)
    time.sleep(0.2)
    return blob


def _csv(blob: bytes) -> pd.DataFrame:
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        text = z.read(z.namelist()[0]).decode()
    first = text.split("\n", 1)[0]
    header = 0 if not first[:1].isdigit() else None
    return pd.read_csv(io.StringIO(text), header=header)


def _ms(t: pd.Series) -> pd.Series:
    t = t.astype("int64")
    return t.where(t < 10**14, t // 1000)  # spot files switched to microseconds in 2025


def klines(blob: bytes) -> pd.DataFrame:
    frame = _csv(blob)
    frame = frame.iloc[:, [0, 4]].copy()
    frame.columns = ["open_time", "close"]
    frame["date"] = pd.to_datetime(_ms(frame["open_time"]), unit="ms", utc=True).dt.strftime(
        "%Y-%m-%d"
    )
    return frame[["date", "close"]].astype({"close": float})


def funding(blob: bytes) -> pd.DataFrame:
    """Rates keyed to the UTC day whose holding interval (00:00, 24:00] contains them."""
    frame = _csv(blob)
    t_col = "calc_time" if "calc_time" in frame else frame.columns[0]
    r_col = "last_funding_rate" if "last_funding_rate" in frame else frame.columns[-1]
    ts = pd.to_datetime(_ms(frame[t_col]), unit="ms", utc=True)
    # Settlements land on the hour; anything at or before 00:00:59 belongs to the prior day.
    day = (ts - pd.Timedelta(minutes=1)).dt.strftime("%Y-%m-%d")
    return pd.DataFrame({"date": day, "rate": frame[r_col].astype(float)})


def build(symbol: str) -> pd.DataFrame:
    parts: dict[str, list[pd.DataFrame]] = {"funding": [], "perp": [], "spot": []}
    for month in months(str(CARRY["first_month"]), LAST_MONTH):
        for kind in parts:
            blob = fetch(kind, symbol, month)
            if blob is not None:
                parts[kind].append(funding(blob) if kind == "funding" else klines(blob))
    fund = pd.concat(parts["funding"]).groupby("date")["rate"].agg(["sum", "count"])
    perp = pd.concat(parts["perp"]).drop_duplicates("date").set_index("date")["close"]
    spot = pd.concat(parts["spot"]).drop_duplicates("date").set_index("date")["close"]
    frame = pd.DataFrame({"spot_close": spot, "perp_close": perp}).join(fund, how="inner")
    frame = frame.rename(columns={"sum": "funding", "count": "n_settlements"}).dropna()
    return frame.reset_index(names="date").assign(symbol=symbol).sort_values("date")


def main() -> int:
    frames = [build(s) for s in CARRY["symbols"]]
    out = pd.concat(frames, ignore_index=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT, index=False)
    for s, g in out.groupby("symbol"):
        print(
            f"{s}: {len(g)} days {g['date'].iloc[0]} -> {g['date'].iloc[-1]}, "
            f"settlements/day {g['n_settlements'].median():.0f}, "
            f"days with gaps {int((g['n_settlements'] < 3).sum())}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
