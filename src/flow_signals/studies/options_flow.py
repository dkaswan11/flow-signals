"""Put/call ratio, 25-delta skew, and a one-session gamma snapshot."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.assemble import build_report
from flow_signals.backtest import SimResult, forward_open_return, simulate
from flow_signals.blocked import PUBLIC_OPTIONS, PUBLIC_WOULD_ADD
from flow_signals.costs import us_equity
from flow_signals.portfolio import book_from_sleeves
from flow_signals.preregister import (
    EQUITY_PC,
    SKEW_25D,
    STARTING_EQUITY,
    trial_count,
)
from flow_signals.risk import RiskLimits
from flow_signals.signals.options_flow import excess_vs_past_median
from flow_signals.signals.order_flow import threshold_long
from flow_signals.studies.order_flow import _oos_frame, _verdict

DATA = Path("data/processed")
ANN = 252.0


def _equity_frame(bars: pd.DataFrame, symbol: str) -> pd.DataFrame:
    part = bars[bars["symbol"] == symbol].sort_values("date").reset_index(drop=True)
    out = part.copy()
    out["open"] = out["tr_open"]
    out["timeframe"] = "1d"
    return out


def _run_symbol(
    frame: pd.DataFrame,
    score: np.ndarray,
    target: np.ndarray,
    strategy: str,
    symbol: str,
    slip: str,
    params: dict[str, Any],
    extra: dict[str, Any],
) -> tuple[dict[str, Any], SimResult]:
    cost = us_equity(symbol).at(slip)
    part, traded, mask = _oos_frame(frame, target, horizon=1)
    risk = RiskLimits(starting_equity=STARTING_EQUITY)
    sim = simulate(
        part["open"].to_numpy(dtype=float),
        part["date"].to_numpy(),
        traded,
        cost,
        risk,
        long_flat=True,
    )
    forward = forward_open_return(frame["open"].to_numpy(dtype=float), 1)
    report = build_report(
        run_id=f"{strategy.replace('_', '-')}-{symbol}-{cost.venue}-slip{slip}",
        strategy=strategy,
        cost=cost,
        risk=risk,
        sim=sim,
        data_window={
            "start": str(frame["date"].iloc[int(np.argmax(mask))]),
            "end": str(frame["date"].iloc[-1]),
            "bar": "1d",
        },
        score=np.where(mask, score, np.nan),
        forward=forward,
        ann_factor=ANN,
        assumptions={
            "research": True,
            "family": "options_flow",
            "symbol": symbol,
            "slippage_multiplier": slip,
            "long_flat": True,
            "params_fit_on": "none; constants in flow_signals.preregister",
            "n_strategies_tried": trial_count(),
            "book_is_aggregate": symbol == "BOOK",
            "price_reference": (
                "Yahoo split-adjusted open, inflated by cash dividends on the ex-date. "
                "Half-spread is an assumption. Yahoo terms restrict automated use; "
                "this is research-only."
            ),
            "strategy_params": params,
            "public_options": PUBLIC_OPTIONS,
            "public_options_would_add": PUBLIC_WOULD_ADD,
            **extra,
        },
    )
    report["assumptions"]["baseline_buy_hold"] = _buy_hold(part, cost, risk)
    report["assumptions"]["exposure"] = float(np.mean(traded > 0))
    report["assumptions"]["verdict"] = _verdict(report)
    return report, sim


def _buy_hold(part: pd.DataFrame, cost: Any, risk: RiskLimits) -> dict[str, float | None]:
    """Long the whole holdout at the same costs: the bar a long/flat rule must clear."""
    ones = np.ones(len(part), dtype=float)
    sim = simulate(
        part["open"].to_numpy(dtype=float),
        part["date"].to_numpy(),
        ones,
        cost,
        risk,
        long_flat=True,
    )
    daily = np.asarray(sim.daily_net, dtype=float)
    sd = float(daily.std(ddof=1)) if daily.size > 1 else 0.0
    sharpe = float(daily.mean() / sd * np.sqrt(ANN)) if sd > 0 else None
    return {"net_pnl": float(sim.net_pnl), "sharpe": sharpe}


def _pc(bars: pd.DataFrame, pc: pd.DataFrame) -> list[dict[str, Any]]:
    spy = _equity_frame(bars, "SPY")
    merged = spy.merge(pc[["date", "pc_ratio"]], on="date", how="inner")
    score = excess_vs_past_median(merged["pc_ratio"].to_numpy(), int(EQUITY_PC["median_window"]))
    target = threshold_long(score, 0.0)
    extra = {
        "signal": "Cboe equity put/call ratio minus its prior 60-session median",
        "history_end": str(pc["date"].iloc[-1]),
        "history_note": (
            "The public Cboe equitypc.csv on cdn.cboe.com ends 2019-10-04. "
            "This is not a test of the post-2019 regime."
        ),
    }
    reports = []
    for slip in ("0x", "1x", "2x"):
        report, _sim = _run_symbol(
            merged, score, target, "opt_equity_pc", "SPY", slip, dict(EQUITY_PC), extra
        )
        reports.append(report)
    return reports


def _skew_symbol(bars: pd.DataFrame, skew: pd.DataFrame, symbol: str) -> pd.DataFrame:
    part = skew[skew["act_symbol"] == symbol].copy()
    part["skew"] = part["put25"] - part["call25"]
    frame = _equity_frame(bars, symbol)
    merged = frame.merge(part[["date", "skew"]], on="date", how="left")
    return merged


def _skew(bars: pd.DataFrame, skew: pd.DataFrame) -> list[dict[str, Any]]:
    present = sorted(skew["act_symbol"].unique())
    wanted = ["SPY", "QQQ", "AAPL"]
    dropped = [symbol for symbol in wanted if symbol not in present]
    frames = []
    scores = []
    targets = []
    for symbol in wanted:
        if symbol not in present:
            continue
        merged = _skew_symbol(bars, skew, symbol).dropna(subset=["open"])
        score = excess_vs_past_median(merged["skew"].to_numpy(), int(SKEW_25D["median_window"]))
        # Days with no chain print are not signals.
        missing = merged["skew"].isna().to_numpy()
        score = np.where(missing, np.nan, score)
        target = threshold_long(score, 0.0)
        frames.append(merged)
        scores.append(score)
        targets.append(target)
    extra = {
        "signal": "25-delta put IV minus 25-delta call IV, minus its prior 20-session median",
        "source": "https://www.dolthub.com/repositories/post-no-preference/options option_chain",
        "dropped_symbols": dropped,
        "dropped_reason": (
            "no 20-30 delta put and call rows for these symbols in that public option_chain table"
            if dropped
            else None
        ),
    }
    reports: list[dict[str, Any]] = []
    for slip in ("0x", "1x", "2x"):
        sims = []
        for frame, score, target, symbol in zip(
            frames,
            scores,
            targets,
            [str(f["symbol"].iloc[0]) for f in frames],
            strict=True,
        ):
            report, sim = _run_symbol(
                frame, score, target, "opt_skew_25d", symbol, slip, dict(SKEW_25D), extra
            )
            reports.append(report)
            part, traded, _mask = _oos_frame(frame, target, horizon=1)
            sims.append(
                simulate(
                    part["open"].to_numpy(dtype=float),
                    part["date"].to_numpy(),
                    traded,
                    us_equity("SPY").at(slip),
                    RiskLimits(starting_equity=STARTING_EQUITY / len(frames)),
                    long_flat=True,
                )
            )
            del sim
        book = book_from_sleeves(sims, STARTING_EQUITY)
        cost = us_equity("SPY").at(slip)
        pooled_s = []
        pooled_f = []
        for frame, score in zip(frames, scores, strict=True):
            _part, _traded, mask = _oos_frame(frame, threshold_long(score, 0.0), 1)
            pooled_s.append(np.where(mask, score, np.nan))
            pooled_f.append(forward_open_return(frame["open"].to_numpy(dtype=float), 1))
        report = build_report(
            run_id=f"opt-skew-25d-BOOK-{cost.venue}-slip{slip}",
            strategy="opt_skew_25d",
            cost=cost,
            risk=RiskLimits(),
            sim=book,
            data_window=reports[-1]["data_window"],
            score=np.concatenate(pooled_s),
            forward=np.concatenate(pooled_f),
            ann_factor=ANN,
            assumptions={
                "research": True,
                "family": "options_flow",
                "symbol": "BOOK",
                "slippage_multiplier": slip,
                "long_flat": True,
                "params_fit_on": "none; constants in flow_signals.preregister",
                "n_strategies_tried": trial_count(),
                "book_is_aggregate": True,
                "sleeve_equity": STARTING_EQUITY / len(frames),
                "strategy_params": dict(SKEW_25D),
                "public_options": PUBLIC_OPTIONS,
                "public_options_would_add": PUBLIC_WOULD_ADD,
                **extra,
            },
        )
        report["assumptions"]["verdict"] = _verdict(report)
        reports.append(report)
    return reports


def _gex_snapshot(path: Path) -> list[dict[str, Any]]:
    rows = [json_row for json_row in _read_jsonl(path)]
    empty = SimResult(
        gross_pnl=0.0,
        fees=0.0,
        spread_cost=0.0,
        slippage_cost=0.0,
        net_pnl=0.0,
        n_trades=0,
        turnover=0.0,
        max_drawdown=0.0,
    )
    cost = us_equity("SPY")
    when = rows[0]["fetched_at"][:10] if rows else "na"
    report = build_report(
        run_id="opt-gex-snapshot-us_equity_retail",
        strategy="opt_gex",
        cost=cost,
        risk=RiskLimits(),
        sim=empty,
        data_window={"start": when, "end": when, "bar": "snapshot"},
        score=np.array([np.nan]),
        forward=np.array([np.nan]),
        ann_factor=ANN,
        assumptions={
            "research": True,
            "family": "options_flow",
            "symbol": "SNAPSHOT",
            "slippage_multiplier": "na",
            "long_flat": True,
            "params_fit_on": "not fit; one chain cannot identify a trading rule",
            "n_strategies_tried": trial_count(),
            "snapshots": rows,
            "history_needed": (
                "A real GEX or volume/OI test needs daily chains with open interest. "
                "About 500 sessions (two years) is the smallest window whose Sharpe "
                "interval is interpretable, and five years is the practical bar. "
                "This file is one session."
            ),
            "paid_data": (
                "ORATS near end-of-day history since 2007 is listed at $599 once "
                "and a tools tier at $99/month; Cboe DataShop lists one symbol-year "
                "of option EOD with greeks at $240 and all symbols since 2012 at "
                "$8,500 (orats.com/compare/orats-vs-cboe-datashop, retrieved 2026-11-27). "
                "Confirm the live price before buying."
            ),
            "public_options": PUBLIC_OPTIONS,
            "public_options_would_add": PUBLIC_WOULD_ADD,
            "unusual_volume": "computed on this snapshot only; no historical open interest",
            "verdict": "not a backtest; one open-interest snapshot cannot score a return",
        },
    )
    return [report]


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    import json

    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def run(root: Path | None = None) -> list[dict[str, Any]]:
    base = root or DATA
    bars = pd.read_parquet(base / "us_equity_1d.parquet")
    pc = pd.read_parquet(base / "cboe_equity_pc.parquet")
    skew = pd.read_parquet(base / "options_skew.parquet")
    reports = _pc(bars, pc)
    reports.extend(_skew(bars, skew))
    reports.extend(_gex_snapshot(base / "option_snapshot.jsonl"))
    return reports
