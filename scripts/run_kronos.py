"""Kronos-small daily forecasts for the pre-registered kronos_small_1d trial. CPU only.

Run with the separate Kronos environment (torch is not a flow-signals dependency):
  ../vendor/kronos-venv/Scripts/python.exe scripts/run_kronos.py ../vendor/Kronos
Weights: NeoQuasar/Kronos-small + NeoQuasar/Kronos-Tokenizer-base (open-source, MIT code).
For each decision day d >= eval_start - 1, the model sees the `lookback` bars ending at
d (nothing later) and forecasts the close of the next bar. Output:
data/processed/kronos_forecasts.parquet (symbol, date, last_close, pred_close).
Sampling is stochastic; seeds are fixed so a rerun reproduces the file.
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path("data/processed")
RAW = Path("data/raw/binance_1d")
BATCH = 16


def crypto_daily(symbol: str) -> pd.DataFrame:
    rows = []
    for path in sorted(RAW.glob(f"{symbol}-1d-*.zip")):
        with zipfile.ZipFile(path) as archive, archive.open(archive.namelist()[0]) as fh:
            for blob in fh:
                p = blob.decode().strip().split(",")
                if not p[0].isdigit():
                    continue
                t = int(p[0])
                t = t // 1000 if t > 10**14 else t  # spot files switched to microseconds in 2025
                rows.append((t, *map(float, p[1:6])))
    frame = pd.DataFrame(rows, columns=["t_ms", "open", "high", "low", "close", "volume"])
    frame["date"] = pd.to_datetime(frame["t_ms"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")
    frame["symbol"] = symbol
    return frame.drop_duplicates("date").sort_values("date").reset_index(drop=True)


def equity_daily(symbol: str) -> pd.DataFrame:
    bars = pd.read_parquet(OUT / "us_equity_1d.parquet")
    part = bars[bars["symbol"] == symbol]
    return part[["symbol", "date", "open", "high", "low", "close", "volume"]].reset_index(drop=True)


def forecasts(frame: pd.DataFrame, predictor: object, kronos: dict) -> pd.DataFrame:
    lookback = int(kronos["lookback"])
    dates = pd.to_datetime(frame["date"])
    start = int(np.searchsorted(frame["date"].to_numpy(), kronos["eval_start"])) - 1
    idx = list(range(max(start, lookback - 1), len(frame) - 1))
    step = dates.diff().median()
    out = []
    for i in range(0, len(idx), BATCH):
        chunk = idx[i : i + BATCH]
        xs = [
            frame.iloc[j - lookback + 1 : j + 1][["open", "high", "low", "close", "volume"]]
            for j in chunk
        ]
        xt = [dates.iloc[j - lookback + 1 : j + 1].reset_index(drop=True) for j in chunk]
        yt = [pd.Series([dates.iloc[j] + step]) for j in chunk]  # the next bar's stamp only
        preds = predictor.predict_batch(  # type: ignore[attr-defined]
            xs,
            xt,
            yt,
            pred_len=1,
            T=float(kronos["temperature"]),
            top_p=float(kronos["top_p"]),
            sample_count=int(kronos["sample_count"]),
            verbose=False,
        )
        for j, pred in zip(chunk, preds, strict=True):
            out.append(
                (
                    frame["symbol"].iloc[j],
                    frame["date"].iloc[j],
                    float(frame["close"].iloc[j]),
                    float(pred["close"].iloc[0]),
                )
            )
        print(f"{frame['symbol'].iloc[0]} {i + len(chunk)}/{len(idx)}", flush=True)
    return pd.DataFrame(out, columns=["symbol", "date", "last_close", "pred_close"])


def main() -> None:
    sys.path.insert(0, sys.argv[1])  # path to the cloned Kronos repo (vendor/Kronos)
    import torch
    from model import Kronos, KronosPredictor, KronosTokenizer

    from flow_signals.preregister import KRONOS

    torch.manual_seed(38)
    np.random.seed(38)
    tokenizer = KronosTokenizer.from_pretrained(KRONOS["tokenizer_id"])
    model = Kronos.from_pretrained(KRONOS["model_id"])
    predictor = KronosPredictor(
        model, tokenizer, device="cpu", max_context=int(KRONOS["max_context"])
    )
    frames = [
        crypto_daily("BTCUSDT"),
        crypto_daily("ETHUSDT"),
        equity_daily("SPY"),
        equity_daily("QQQ"),
    ]
    pd.concat(frames[:2]).to_parquet(OUT / "crypto_1d.parquet", index=False)
    # One file per symbol so an interrupted run keeps finished symbols and resumes.
    parts = Path("data/raw/kronos")
    parts.mkdir(parents=True, exist_ok=True)
    for frame in frames:
        path = parts / f"{frame['symbol'].iloc[0]}.parquet"
        if path.exists():
            print(f"skip {path} (done)")
            continue
        forecasts(frame, predictor, KRONOS).to_parquet(path, index=False)
    result = pd.concat([pd.read_parquet(p) for p in sorted(parts.glob("*.parquet"))])
    result.to_parquet(OUT / "kronos_forecasts.parquet", index=False)
    print(f"wrote {len(result)} forecasts")


if __name__ == "__main__":
    main()
