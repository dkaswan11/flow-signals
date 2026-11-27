"""Walk-forward order-flow studies on the vendored Binance panels."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.assemble import build_report
from flow_signals.backtest import forward_open_return, holdout_mask, simulate
from flow_signals.costs import CostSchedule, coinbase_advanced_us, kraken_pro
from flow_signals.portfolio import book_from_sleeves
from flow_signals.preregister import (
    ABSORPTION_1M,
    CVD_1H,
    HOLDOUT_FRACTION,
    IMBALANCE_1M,
    LARGE_PRINT_1M,
    STARTING_EQUITY,
    trial_count,
)
from flow_signals.risk import RiskLimits
from flow_signals.signals.order_flow import (
    absorption_score,
    cvd_score,
    imbalance_score,
    large_print_score,
    threshold_long,
)

DATA = Path("data/processed")
ANN = 365.0


def _panel(path: Path) -> pd.DataFrame:
    frame = pd.read_parquet(path)
    frame = frame.sort_values(["symbol", "ts"]).reset_index(drop=True)
    return frame


def _oos_frame(
    frame: pd.DataFrame, target: np.ndarray, horizon: int
) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """Keep one bar before the holdout so the first out-of-sample decision can fill."""

    mask = holdout_mask(len(frame), HOLDOUT_FRACTION, embargo=horizon)
    if not bool(mask.any()):
        raise ValueError("holdout is empty")
    start = int(np.argmax(mask))
    cut = max(start - 1, 0)
    part = frame.iloc[cut:].reset_index(drop=True)
    traded = np.zeros(len(part), dtype=float)
    traded[start - cut :] = target[start:]
    return part, traded, mask


def _one(
    frame: pd.DataFrame,
    score: np.ndarray,
    target: np.ndarray,
    horizon: int,
    cost: CostSchedule,
    *,
    strategy: str,
    symbol: str,
    run_id: str,
    equity: float,
    slip: str,
) -> tuple[dict[str, Any], Any]:
    part, traded, mask = _oos_frame(frame, target, horizon)
    risk = RiskLimits(starting_equity=equity)
    sim = simulate(
        part["open"].to_numpy(dtype=float),
        part["ts"].str.slice(0, 10).to_numpy(),
        traded,
        cost,
        risk,
        long_flat=True,
    )
    forward = forward_open_return(frame["open"].to_numpy(dtype=float), horizon)
    scored = np.where(mask, score, np.nan)
    report = build_report(
        run_id=run_id,
        strategy=strategy,
        cost=cost,
        risk=risk,
        sim=sim,
        data_window={
            "start": str(frame["ts"].iloc[int(np.argmax(mask))])[:10],
            "end": str(frame["ts"].iloc[-1])[:10],
            "bar": str(frame["timeframe"].iloc[0]),
        },
        score=scored,
        forward=forward,
        ann_factor=ANN,
        assumptions=_assumptions(symbol, slip, strategy, frame),
    )
    report["assumptions"]["verdict"] = _verdict(report)
    return report, sim


def _assumptions(symbol: str, slip: str, strategy: str, frame: pd.DataFrame) -> dict[str, Any]:
    return {
        "research": True,
        "family": "order_flow",
        "symbol": symbol,
        "slippage_multiplier": slip,
        "long_flat": True,
        "params_fit_on": "none; constants in flow_signals.preregister",
        "n_strategies_tried": trial_count(),
        "book_is_aggregate": symbol == "BOOK",
        "data_venue": "binance_spot",
        "price_reference": "kline or aggTrade open treated as mid; half-spread is an assumption",
        "rows": int(len(frame)),
        "strategy_params": {
            "of_imbalance_1m": IMBALANCE_1M,
            "of_cvd_1h": CVD_1H,
            "of_absorption_1m": ABSORPTION_1M,
            "of_large_print_1m": LARGE_PRINT_1M,
        }[strategy],
    }


def _verdict(report: dict[str, Any]) -> str:
    sharpe = report["sharpe"]
    net = report["net_pnl"]
    if sharpe is None:
        return "too few holdout days to estimate a Sharpe"
    if net > 0 and sharpe["ci_low"] > 0:
        return "holdout net is positive and the Sharpe interval is above zero"
    if net > 0:
        return "holdout net is positive but the Sharpe interval includes zero or worse"
    return "no profit after costs on this holdout"


def _symbol_frames(frame: pd.DataFrame) -> list[pd.DataFrame]:
    frames = []
    symbols = sorted(frame["symbol"].unique())
    # Inner timestamps so sleeves share a clock.
    common = None
    grouped = {symbol: part.reset_index(drop=True) for symbol, part in frame.groupby("symbol")}
    for part in grouped.values():
        stamps = set(part["ts"])
        common = stamps if common is None else common & stamps
    assert common is not None
    for symbol in symbols:
        part = grouped[symbol]
        part = part[part["ts"].isin(common)].drop_duplicates("ts").sort_values("ts")
        frames.append(part.reset_index(drop=True))
    return frames


def _run_rule(
    frames: list[pd.DataFrame],
    scores: list[np.ndarray],
    targets: list[np.ndarray],
    horizon: int,
    strategy: str,
) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    venues = (coinbase_advanced_us, kraken_pro)
    slips = ("0x", "1x", "2x")
    for slip in slips:
        for factory in venues:
            cost = factory().at(slip)
            symbol_reports = []
            for frame, score, target in zip(frames, scores, targets, strict=True):
                symbol = str(frame["symbol"].iloc[0])
                run_id = f"{strategy.replace('_', '-')}-{symbol}-{cost.venue}-slip{slip}"
                report, _sim = _one(
                    frame,
                    score,
                    target,
                    horizon,
                    cost,
                    strategy=strategy,
                    symbol=symbol,
                    run_id=run_id,
                    equity=STARTING_EQUITY,
                    slip=slip,
                )
                symbol_reports.append(report)
            book_cost = factory().at(slip)
            # Resimulate sleeves on a split notional so the book is $10k, not $20k.
            split = []
            for frame, target in zip(frames, targets, strict=True):
                part, traded, _mask = _oos_frame(frame, target, horizon)
                split.append(
                    simulate(
                        part["open"].to_numpy(dtype=float),
                        part["ts"].str.slice(0, 10).to_numpy(),
                        traded,
                        book_cost,
                        RiskLimits(starting_equity=STARTING_EQUITY / len(frames)),
                        long_flat=True,
                    )
                )
            book = book_from_sleeves(split, STARTING_EQUITY)
            # Pooled OOS scores for the book IC.
            pooled_score = []
            pooled_fwd = []
            for frame, score in zip(frames, scores, strict=True):
                mask = holdout_mask(len(frame), HOLDOUT_FRACTION, embargo=horizon)
                forward = forward_open_return(frame["open"].to_numpy(dtype=float), horizon)
                pooled_score.append(np.where(mask, score, np.nan))
                pooled_fwd.append(forward)
            book_report = build_report(
                run_id=f"{strategy.replace('_', '-')}-BOOK-{book_cost.venue}-slip{slip}",
                strategy=strategy,
                cost=book_cost,
                risk=RiskLimits(starting_equity=STARTING_EQUITY),
                sim=book,
                data_window=symbol_reports[0]["data_window"],
                score=np.concatenate(pooled_score),
                forward=np.concatenate(pooled_fwd),
                ann_factor=ANN,
                assumptions=_assumptions("BOOK", slip, strategy, frames[0]),
            )
            book_report["assumptions"]["verdict"] = _verdict(book_report)
            book_report["assumptions"]["sleeve_equity"] = STARTING_EQUITY / len(frames)
            reports.extend(symbol_reports)
            reports.append(book_report)
    return reports


def run(root: Path | None = None) -> list[dict[str, Any]]:
    base = root or DATA
    reports: list[dict[str, Any]] = []
    minute = _panel(base / "crypto_1m.parquet")
    hour = _panel(base / "crypto_1h.parquet")
    prints = _panel(base / "crypto_agg_1m.parquet")

    m_frames = _symbol_frames(minute)
    reports.extend(
        _run_rule(
            m_frames,
            [_imb(f)[0] for f in m_frames],
            [_imb(f)[1] for f in m_frames],
            int(IMBALANCE_1M["horizon_bars"]),
            "of_imbalance_1m",
        )
    )
    h_frames = _symbol_frames(hour)
    reports.extend(
        _run_rule(
            h_frames,
            [_cvd(f)[0] for f in h_frames],
            [_cvd(f)[1] for f in h_frames],
            int(CVD_1H["horizon_bars"]),
            "of_cvd_1h",
        )
    )
    p_frames = _symbol_frames(prints)
    reports.extend(
        _run_rule(
            p_frames,
            [_abs(f)[0] for f in p_frames],
            [_abs(f)[1] for f in p_frames],
            int(ABSORPTION_1M["horizon_bars"]),
            "of_absorption_1m",
        )
    )
    reports.extend(
        _run_rule(
            p_frames,
            [_large(f)[0] for f in p_frames],
            [_large(f)[1] for f in p_frames],
            int(LARGE_PRINT_1M["horizon_bars"]),
            "of_large_print_1m",
        )
    )
    return reports


def _imb(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    score = imbalance_score(
        frame["taker_buy_volume"].to_numpy(dtype=float),
        frame["volume"].to_numpy(dtype=float),
        int(IMBALANCE_1M["lookback"]),
    )
    return score, threshold_long(score, float(IMBALANCE_1M["threshold"]))


def _cvd(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    score = cvd_score(
        frame["taker_buy_volume"].to_numpy(dtype=float),
        frame["volume"].to_numpy(dtype=float),
        int(CVD_1H["lookback"]),
        int(CVD_1H["z_window"]),
    )
    return score, threshold_long(score, float(CVD_1H["z_entry"]))


def _abs(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    score = absorption_score(
        frame["open"].to_numpy(dtype=float),
        frame["close"].to_numpy(dtype=float),
        frame["volume"].to_numpy(dtype=float),
        int(ABSORPTION_1M["vol_window"]),
        float(ABSORPTION_1M["vol_z"]),
        float(ABSORPTION_1M["ret_z_max"]),
    )
    return score, threshold_long(score, 0.0)


def _large(frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    score = large_print_score(
        frame["large_buy_qty"].to_numpy(dtype=float),
        frame["large_sell_qty"].to_numpy(dtype=float),
        frame["volume"].to_numpy(dtype=float),
    )
    return score, threshold_long(score, float(LARGE_PRINT_1M["threshold"]))
