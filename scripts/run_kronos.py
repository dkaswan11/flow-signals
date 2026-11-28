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
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path("data/processed")
RAW = Path("data/raw/binance_1d")
BATCH = 16
COLS = ["symbol", "date", "last_close", "pred_close"]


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


def forecasts(
    frame: pd.DataFrame,
    predictor: object,
    kronos: dict,
    partial: Path | None = None,
    deadline: float | None = None,
) -> pd.DataFrame | None:
    """All forecasts for one symbol, or None if `deadline` hit first (progress kept).

    With `partial`, rows are saved after every batch and a rerun resumes from them. Each
    batch reseeds torch/numpy with 38 + batch index, so chunked and one-shot runs give the
    same numbers. (BTC's file predates this and used one seed at the start.)
    """
    import torch

    lookback = int(kronos["lookback"])
    dates = pd.to_datetime(frame["date"])
    start = int(np.searchsorted(frame["date"].to_numpy(), kronos["eval_start"])) - 1
    idx = list(range(max(start, lookback - 1), len(frame) - 1))
    step = dates.diff().median()
    out = []
    if partial is not None and partial.exists():
        out = list(pd.read_parquet(partial).itertuples(index=False, name=None))
    for i in range(len(out), len(idx), BATCH):
        if deadline is not None and time.monotonic() > deadline:
            return None
        torch.manual_seed(38 + i // BATCH)
        np.random.seed(38 + i // BATCH)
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
        if partial is not None:
            pd.DataFrame(out, columns=COLS).to_parquet(partial, index=False)
        print(f"{frame['symbol'].iloc[0]} {i + len(chunk)}/{len(idx)}", flush=True)
    return pd.DataFrame(out, columns=COLS)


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
    loaders = {
        "BTCUSDT": lambda: crypto_daily("BTCUSDT"),
        "ETHUSDT": lambda: crypto_daily("ETHUSDT"),
        "SPY": lambda: equity_daily("SPY"),
        "QQQ": lambda: equity_daily("QQQ"),
    }
    # Optional: --symbol X runs one symbol; --minutes N stops cleanly after N minutes and
    # keeps progress in data/raw/kronos/X.partial.parquet (rerun the same command to resume).
    args = sys.argv[2:]
    only = args[args.index("--symbol") + 1] if "--symbol" in args else None
    minutes = float(args[args.index("--minutes") + 1]) if "--minutes" in args else None
    deadline = time.monotonic() + minutes * 60 if minutes else None
    parts = Path("data/raw/kronos")
    parts.mkdir(parents=True, exist_ok=True)
    for symbol, load in loaders.items():
        if only and symbol != only:
            continue
        path = parts / f"{symbol}.parquet"
        if path.exists():
            print(f"skip {path} (done)")
            continue
        partial = parts / f"{symbol}.partial.parquet"
        result = forecasts(load(), predictor, KRONOS, partial=partial, deadline=deadline)
        if result is None:
            print(f"{symbol}: time budget reached; rerun the same command to resume", flush=True)
            return
        result.to_parquet(path, index=False)
        partial.unlink(missing_ok=True)
    done = sorted(p for p in parts.glob("*.parquet") if not p.name.endswith(".partial.parquet"))
    result = pd.concat([pd.read_parquet(p) for p in done])
    result.to_parquet(OUT / "kronos_forecasts.parquet", index=False)
    print(f"wrote {len(result)} forecasts for {[p.stem for p in done]}")


if __name__ == "__main__":
    main()
