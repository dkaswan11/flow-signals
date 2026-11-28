"""Kronos-small daily direction trial (kronos_small_1d) scored after the model's cutoff.

Forecasts come from scripts/run_kronos.py (separate torch environment). Rule, frozen in
preregister.KRONOS: long for the next bar when the forecast close is above the last close,
else flat. Every forecast dated >= eval_start - 1 is out of sample: nothing is fit here.
Baselines (comparisons, not extra trials): buy-and-hold, last-return sign, 20-bar MA sign.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.assemble import build_report
from flow_signals.backtest import forward_open_return, simulate
from flow_signals.costs import coinbase_advanced_us, kraken_pro, us_equity
from flow_signals.preregister import KRONOS, STARTING_EQUITY, trial_count
from flow_signals.risk import RiskLimits
from flow_signals.studies.order_flow import _verdict

DATA = Path("data/processed")
CRYPTO = ("BTCUSDT", "ETHUSDT")


def _bars(base: Path, symbol: str) -> pd.DataFrame:
    if symbol in CRYPTO:
        frame = pd.read_parquet(base / "crypto_1d.parquet")
        return frame[frame["symbol"] == symbol].sort_values("date").reset_index(drop=True)
    bars = pd.read_parquet(base / "us_equity_1d.parquet")
    part = bars[bars["symbol"] == symbol].sort_values("date").reset_index(drop=True)
    return part.assign(open=part["tr_open"])  # dividend-inclusive opens for PnL


def targets(frame: pd.DataFrame) -> dict[str, np.ndarray]:
    close = frame["close"].to_numpy(dtype=float)
    ma = pd.Series(close).rolling(int(KRONOS["ma_window"])).mean().to_numpy()
    last_ret = np.concatenate(([np.nan], close[1:] / close[:-1] - 1.0))
    pred = frame["pred_close"].to_numpy(dtype=float) / close - 1.0
    return {
        "kronos": np.where(np.isfinite(pred) & (pred > 0), 1.0, 0.0),
        "last_return_sign": np.where(last_ret > 0, 1.0, 0.0),
        "ma20_sign": np.where(close > ma, 1.0, 0.0),
        "buy_hold": np.ones(len(frame)),
        "_score": pred,
    }


def _costs(symbol: str) -> list[Any]:
    if symbol in CRYPTO:
        return [coinbase_advanced_us(), kraken_pro()]
    return [us_equity(symbol)]


def symbol_frames(base: Path) -> dict[str, pd.DataFrame]:
    """Bars joined with forecasts per symbol, trimmed to a 25-bar MA warm-up before the first."""
    path = base / "kronos_forecasts.parquet"
    if not path.exists():
        return {}
    preds = pd.read_parquet(path)
    out: dict[str, pd.DataFrame] = {}
    for symbol in sorted(preds["symbol"].unique()):
        bars = _bars(base, symbol)
        frame = bars.merge(
            preds[preds["symbol"] == symbol][["date", "pred_close"]], on="date", how="left"
        )
        first = frame.index[frame["pred_close"].notna()]
        if len(first) < 30:
            continue
        out[symbol] = frame.iloc[int(first[0]) - 25 :].reset_index(drop=True)
    return out


def simulate_rule(frame: pd.DataFrame, name: str, cost: Any) -> Any:
    """Simulate one rule (kronos or a baseline) on the live (forecast) span only."""
    tgt = targets(frame)
    live = frame["pred_close"].notna().to_numpy()
    target = np.where(live, tgt[name], 0.0)
    start = int(np.argmax(live))
    part = frame.iloc[start:].reset_index(drop=True)
    return simulate(
        part["open"].to_numpy(dtype=float),
        part["date"].to_numpy(),
        target[start:],
        cost,
        RiskLimits(starting_equity=STARTING_EQUITY),
        long_flat=True,
    )


def run(root: Path | None = None) -> list[dict[str, Any]]:
    base = root or DATA
    reports: list[dict[str, Any]] = []
    for symbol, frame in symbol_frames(base).items():
        tgt = targets(frame)
        live = frame["pred_close"].notna().to_numpy()
        forward = forward_open_return(frame["open"].to_numpy(dtype=float), 1)
        for schedule in _costs(symbol):
            for slip in ("0x", "1x", "2x"):
                cost = schedule.at(slip)
                for name in ("kronos", "last_return_sign", "ma20_sign", "buy_hold"):
                    reports.append(_one(frame, tgt, live, forward, name, symbol, cost, slip))
    return reports


def _one(
    frame: pd.DataFrame,
    tgt: dict[str, np.ndarray],
    live: np.ndarray,
    forward: np.ndarray,
    name: str,
    symbol: str,
    cost: Any,
    slip: str,
) -> dict[str, Any]:
    target = np.where(live, tgt[name], 0.0)
    risk = RiskLimits(starting_equity=STARTING_EQUITY)
    start = int(np.argmax(live))
    part = frame.iloc[start:].reset_index(drop=True)
    sim = simulate_rule(frame, name, cost)
    strategy = "kronos_small_1d" if name == "kronos" else f"kronos_baseline_{name}"
    report = build_report(
        run_id=f"{strategy.replace('_', '-')}-{symbol}-{cost.venue}-slip{slip}",
        strategy=strategy,
        cost=cost,
        risk=risk,
        sim=sim,
        data_window={
            "start": str(part["date"].iloc[0]),
            "end": str(part["date"].iloc[-1]),
            "bar": "1d",
        },
        score=np.where(live, tgt["_score"], np.nan)[start:]
        if name == "kronos"
        else np.full(len(part), np.nan),
        forward=forward[start:],
        ann_factor=365.0 if symbol in CRYPTO else 252.0,
        assumptions={
            "research": True,
            "family": "kronos",
            "symbol": symbol,
            "slippage_multiplier": slip,
            "long_flat": True,
            "params_fit_on": "none; released weights, preregister.KRONOS",
            "n_strategies_tried": trial_count(),
            "model": KRONOS["model_id"],
            "eval_start": KRONOS["eval_start"],
            "leakage_note": "Kronos paper states pretraining through June 2024; identity of the "
            "released checkpoint with that cutoff is unconfirmed.",
            "exposure": float(np.mean(target[start:])),
            "baseline": name != "kronos",
        },
    )
    report["assumptions"]["verdict"] = _verdict(report)
    return report
