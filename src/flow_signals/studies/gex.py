"""GEX Phase A: daily regime and volatility tests on free data (docs/GEX.md, trial S1).

Inputs (data/processed): SPY daily bars (Yahoo, research-only), SqueezeMetrics daily SPX
GEX, and daily ^VIX. A value dated d is known at the close of d and acts on d+1.
Phase B (S2, S3) needs SPY minute bars and Phase C (walls, flip, S4) needs an archive of
OCC open interest; both are reported as blocked here rather than approximated.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.assemble import build_report
from flow_signals.backtest import SimResult, simulate
from flow_signals.costs import us_equity
from flow_signals.preregister import GEX_RULES, STARTING_EQUITY, trial_count
from flow_signals.risk import RiskLimits
from flow_signals.signals.gex import inverse_size, partial_spearman, s1_size, trailing_percentile
from flow_signals.studies.options_flow import _buy_hold
from flow_signals.studies.order_flow import _oos_frame, _verdict

DATA = Path("data/processed")
ANN = 252.0
RV_WINDOW = 20


def panel(base: Path) -> pd.DataFrame:
    bars = pd.read_parquet(base / "us_equity_1d.parquet")
    spy = bars[bars["symbol"] == "SPY"].sort_values("date")
    dix = pd.read_parquet(base / "gex_dix.parquet")
    vix = pd.read_parquet(base / "vix_1d.parquet")[["date", "close"]].rename(
        columns={"close": "vix"}
    )
    frame = spy.merge(dix[["date", "gex"]], on="date").merge(vix, on="date")
    frame = frame.reset_index(drop=True)
    frame["open"] = frame["tr_open"]  # total-return opens drive the PnL
    logret = np.log(frame["close"]).diff()
    window = int(GEX_RULES["pct_window"])
    frame["rv20"] = logret.rolling(RV_WINDOW).std()
    frame["gex_pct"] = trailing_percentile(frame["gex"].to_numpy(), window)
    frame["vix_pct"] = trailing_percentile(frame["vix"].to_numpy(), window)
    frame["rv_pct"] = trailing_percentile(frame["rv20"].to_numpy(), window)
    # Targets: tomorrow's absolute close-to-close move and tomorrow's high-low range.
    frame["absr_next"] = logret.shift(-1).abs()
    frame["range_next"] = np.log(frame["high"] / frame["low"]).shift(-1)
    return frame


def vol_prediction(frame: pd.DataFrame, mask: np.ndarray) -> dict[str, Any]:
    """Spearman of GEX (level) vs next-day vol, raw and with RV / RV+VIX controls."""
    out: dict[str, Any] = {}
    for split, rows in (("in_sample", ~mask), ("holdout", mask)):
        part = frame[rows]
        for target in ("absr_next", "range_next"):
            gex = part["gex"].to_numpy()
            y = part[target].to_numpy()
            rv = part["rv20"].to_numpy()
            vix = part["vix"].to_numpy()
            for name, controls in (("raw", []), ("ctrl_rv", [rv]), ("ctrl_rv_vix", [rv, vix])):
                r, p, n = partial_spearman(gex, y, controls)
                out[f"{split}.{target}.{name}"] = {"rho": r, "p": p, "n": n}
    return out


def _paired_sharpe_diff(a: np.ndarray, b: np.ndarray, block: int = 5, reps: int = 1000) -> dict:
    """Circular block bootstrap of Sharpe(a) - Sharpe(b) on the same days."""
    n = min(len(a), len(b))
    a, b = np.asarray(a[:n], float), np.asarray(b[:n], float)

    def sharpe(x: np.ndarray) -> float:
        sd = float(x.std(ddof=1))
        return float(x.mean() / sd * math.sqrt(ANN)) if sd > 0 else float("nan")

    point = sharpe(a) - sharpe(b)
    rng = np.random.default_rng(38)
    diffs = []
    for _ in range(reps):
        starts = rng.integers(0, n, size=int(math.ceil(n / block)))
        idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n] % n
        diffs.append(sharpe(a[idx]) - sharpe(b[idx]))
    finite = np.asarray([d for d in diffs if np.isfinite(d)])
    return {
        "point": point,
        "ci_low": float(np.quantile(finite, 0.025)),
        "ci_high": float(np.quantile(finite, 0.975)),
    }


def _overlay(
    frame: pd.DataFrame, size: np.ndarray, slip: str
) -> tuple[pd.DataFrame, SimResult, RiskLimits, Any]:
    cost = us_equity("SPY").at(slip)
    part, traded, _mask = _oos_frame(frame, size, int(GEX_RULES["embargo_sessions"]))
    risk = RiskLimits(starting_equity=STARTING_EQUITY)
    sim = simulate(
        part["open"].to_numpy(dtype=float),
        part["date"].to_numpy(),
        traded,
        cost,
        risk,
        long_flat=True,
    )
    return part, sim, risk, cost


def run(root: Path | None = None) -> list[dict[str, Any]]:
    base = root or DATA
    frame = panel(base)
    _part, _traded, mask = _oos_frame(
        frame, np.zeros(len(frame)), int(GEX_RULES["embargo_sessions"])
    )
    prediction = vol_prediction(frame, mask)
    floor = float(GEX_RULES["s1_size_floor"])
    sizes = {
        "gex": s1_size(frame["gex_pct"].to_numpy(), floor),
        "vix": inverse_size(frame["vix_pct"].to_numpy(), floor),
        "rv": inverse_size(frame["rv_pct"].to_numpy(), floor),
        "buyhold": np.ones(len(frame)),
    }
    reports: list[dict[str, Any]] = []
    for slip in ("1x", "2x"):
        sims = {name: _overlay(frame, size, slip) for name, size in sizes.items()}
        daily = {name: np.asarray(s[1].daily_net) / STARTING_EQUITY for name, s in sims.items()}
        for name, (part, sim, risk, cost) in sims.items():
            strategy = "gex_vol_filter" if name == "gex" else f"overlay_{name}"
            extra: dict[str, Any] = {
                "overlay": name,
                "size_rule": {
                    "gex": "clip(gex_pct_252, 0.5, 1)",
                    "vix": "clip(1 - vix_pct_252, 0.5, 1) (baseline)",
                    "rv": "clip(1 - rv20_pct_252, 0.5, 1) (baseline)",
                    "buyhold": "1.0 (baseline)",
                }[name],
                "mean_size": float(np.mean(_traded_size(frame, sizes[name]))),
                "sharpe_minus_buyhold": _paired_sharpe_diff(daily[name], daily["buyhold"]),
            }
            if name == "gex":
                extra["sharpe_minus_vix_overlay"] = _paired_sharpe_diff(daily["gex"], daily["vix"])
                extra["sharpe_minus_rv_overlay"] = _paired_sharpe_diff(daily["gex"], daily["rv"])
                extra["vol_prediction"] = prediction
                extra["go"] = _go(prediction, extra, sims)
            reports.append(_report(frame, part, sim, risk, cost, strategy, name, slip, extra))
    return reports


def _traded_size(frame: pd.DataFrame, size: np.ndarray) -> np.ndarray:
    _part, traded, _mask = _oos_frame(frame, size, int(GEX_RULES["embargo_sessions"]))
    return traded[1:]


def _go(prediction: dict[str, Any], extra: dict[str, Any], sims: dict[str, Any]) -> dict:
    ctrl = prediction["holdout.absr_next.ctrl_rv_vix"]
    vol_ok = ctrl["rho"] is not None and ctrl["rho"] <= -0.10 and (ctrl["p"] or 1) < 0.01
    diff = extra["sharpe_minus_buyhold"]["point"]
    dd_ok = sims["gex"][1].max_drawdown <= sims["buyhold"][1].max_drawdown
    return {
        "rule": "holdout partial rho (RV+VIX controls) <= -0.10 with p < 0.01, AND overlay "
        "Sharpe >= buy-hold + 0.10 with max drawdown not worse (docs/GEX.md, spec 5.8)",
        "vol_prediction_pass": bool(vol_ok),
        "overlay_sharpe_pass": bool(diff >= 0.10),
        "drawdown_pass": bool(dd_ok),
        "go": bool(vol_ok and diff >= 0.10 and dd_ok),
    }


def _report(
    frame: pd.DataFrame,
    part: pd.DataFrame,
    sim: SimResult,
    risk: RiskLimits,
    cost: Any,
    strategy: str,
    name: str,
    slip: str,
    extra: dict[str, Any],
) -> dict[str, Any]:
    report = build_report(
        run_id=f"{strategy.replace('_', '-')}-SPY-{cost.venue}-slip{slip}",
        strategy=strategy,
        cost=cost,
        risk=risk,
        sim=sim,
        data_window={
            "start": str(part["date"].iloc[1]),
            "end": str(part["date"].iloc[-1]),
            "bar": "1d",
        },
        score=np.full(len(part), np.nan),
        forward=np.full(len(part), np.nan),
        ann_factor=ANN,
        assumptions={
            "research": True,
            "family": "gex",
            "symbol": "SPY",
            "slippage_multiplier": slip,
            "long_flat": True,
            "params_fit_on": "none; constants in flow_signals.preregister.GEX_RULES",
            "n_strategies_tried": trial_count(),
            "gex_source": "SqueezeMetrics DIX.csv daily SPX GEX (their method); value at close d "
            "sizes the position from the open of d+1",
            "price_reference": "Yahoo SPY open with cash dividends (research-only)",
            "blocked": {
                "gex_open_reversal": "BLOCKED: needs SPY minute bars (Alpaca paper keys)",
                "gex_lasthalf_momentum": "BLOCKED: needs SPY minute bars (Alpaca paper keys)",
                "gex_flip_cross": "BLOCKED: needs >= 120 sessions of archived OCC OI + IV",
            },
            "baseline_buy_hold": _buy_hold(part, cost, risk),
            **extra,
        },
    )
    report["assumptions"]["verdict"] = _verdict(report)
    return report
