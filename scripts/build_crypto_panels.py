"""Build the vendored crypto panels from Binance public archives already on disk.

Usage: python3 scripts/build_crypto_panels.py /tmp/flow-data
The archives are not committed. data/processed is.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from flow_signals.data.binance import minute_bars_from_prints, read_kline_zip
from flow_signals.preregister import LARGE_PRINT_1M
from flow_signals.store import write_bars

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "processed"


def _klines(raw: Path, timeframe: str) -> pd.DataFrame:
    frames = []
    for symbol in ("BTCUSDT", "ETHUSDT"):
        paths = sorted((raw / "klines").glob(f"{symbol}-{timeframe}-*.zip"))
        if not paths:
            raise FileNotFoundError(f"no {symbol} {timeframe} zips in {raw}")
        parts = [read_kline_zip(path, symbol, timeframe) for path in paths]
        frames.append(pd.concat(parts, ignore_index=True))
    out = pd.concat(frames, ignore_index=True)
    return (
        out.drop_duplicates(["symbol", "ts"]).sort_values(["symbol", "ts"]).reset_index(drop=True)
    )


def _read_prints(path: Path) -> pd.DataFrame:
    return pd.read_csv(
        path,
        header=None,
        usecols=[1, 2, 5, 6],
        names=["price", "qty", "ts_raw", "buyer_maker"],
    )


def _agg(raw: Path) -> pd.DataFrame:
    frames = []
    quantile = float(LARGE_PRINT_1M["quantile"])
    for symbol in ("BTCUSDT", "ETHUSDT"):
        paths = sorted((raw / "agg").glob(f"{symbol}-aggTrades-*.zip"))
        if not paths:
            raise FileNotFoundError(f"no {symbol} aggTrades in {raw}")
        rebuilt = []
        prior_q: float | None = None
        for path in paths:
            prints = _read_prints(path)
            if prior_q is None:
                threshold = pd.Series(np.nan, index=prints.index)
            else:
                threshold = pd.Series(prior_q, index=prints.index)
            bars = minute_bars_from_prints(
                prints["ts_raw"],
                prints["price"],
                prints["qty"],
                prints["buyer_maker"],
                prior_large_qty=threshold,
            )
            rebuilt.append(bars)
            prior_q = float(prints["qty"].quantile(quantile))
            print(f"{path.name} minutes={len(bars)} prior_q={prior_q:.6f}", flush=True)
        panel = pd.concat(rebuilt, ignore_index=True)
        panel["symbol"] = symbol
        panel["venue"] = "binance_spot"
        panel["timeframe"] = "1m"
        frames.append(panel)
    out = pd.concat(frames, ignore_index=True)
    return (
        out.drop_duplicates(["symbol", "ts"]).sort_values(["symbol", "ts"]).reset_index(drop=True)
    )


def main() -> None:
    raw = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/flow-data")
    OUT.mkdir(parents=True, exist_ok=True)
    minute = _klines(raw, "1m")
    hour = _klines(raw, "1h")
    prints = _agg(raw)
    write_bars(minute, OUT / "crypto_1m.parquet")
    write_bars(hour, OUT / "crypto_1h.parquet")
    prints.to_parquet(OUT / "crypto_agg_1m.parquet", index=False)
    manifest = {
        "crypto_1m": {
            "rows": int(len(minute)),
            "start": minute["ts"].iloc[0],
            "end": minute["ts"].iloc[-1],
        },
        "crypto_1h": {
            "rows": int(len(hour)),
            "start": hour["ts"].iloc[0],
            "end": hour["ts"].iloc[-1],
        },
        "crypto_agg_1m": {
            "rows": int(len(prints)),
            "start": prints["ts"].iloc[0],
            "end": prints["ts"].iloc[-1],
        },
        "source": "https://data.binance.vision/data/spot/ public archives, no API key",
    }
    (OUT / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
