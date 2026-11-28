"""GEX Phase B: intraday trials S2 (open reversal) and S3 (last-half-hour momentum).

Rules are frozen in preregister.GEX_RULES and docs/GEX.md. The regime is the sign of the
prior-close SqueezeMetrics GEX (walls are not available historically, so S2 uses its
pre-registered 2-hour exit). Decisions use bars that have closed; entries fill at the
next 1-minute bar's open. Costs are us_equity half-spread + slippage per side.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.assemble import build_report
from flow_signals.backtest import SimResult
from flow_signals.costs import us_equity
from flow_signals.preregister import GEX_RULES, STARTING_EQUITY, trial_count
from flow_signals.risk import RiskLimits
from flow_signals.signals.gex import trailing_percentile
from flow_signals.studies.order_flow import _verdict

DATA = Path("data/processed")
ANN = 252.0
STOP_EXTRA = 1e-4


def _hhmm(ts: pd.Series) -> pd.Series:
    return ts.dt.hour * 100 + ts.dt.minute


def session_table(bars: pd.DataFrame, ctx: pd.DataFrame) -> pd.DataFrame:
    """One row per session with the inputs both rules need (all known at decision time)."""
    bars = bars.assign(hhmm=_hhmm(bars["ts"]))
    g = bars.groupby("session")
    first = bars[bars["hhmm"] < 1000].groupby("session")
    out = pd.DataFrame(
        {
            "open930": g["open"].first(),
            "close_day": g["close"].last(),
            "last_bar": g["hhmm"].max(),
            "r30": first["close"].last() / g["open"].first() - 1.0,
            "range30": first["high"].max() - first["low"].min(),
        }
    )
    out["prior_close"] = out["close_day"].shift(1)
    out["sigma30"] = out["r30"].shift(1).rolling(int(GEX_RULES["s2_sigma_window"])).std()
    daily_ret = np.log(out["close_day"]).diff()
    out["rv20"] = daily_ret.rolling(20).std()
    out = out.reset_index().merge(ctx, on="session", how="left")
    window = int(GEX_RULES["pct_window"])
    out["vix_calm"] = (
        out["vix_prior_close"] < pd.Series(out["vix_prior_close"]).shift(1).rolling(window).median()
    )
    rv_prior = out["rv20"].shift(1)
    out["rv_calm"] = rv_prior < rv_prior.shift(1).rolling(window).median()
    out["gex_pct_chk"] = trailing_percentile(out["gex"].to_numpy(), window)
    return out


def _trade_s2(day: pd.DataFrame, row: pd.Series, cost_side: float) -> float | None:
    """Long at the 10:00 bar open; exit 2 h later, at the flat time, or at the stop."""
    entry_bar = day[day["hhmm"] >= 1000]
    if entry_bar.empty:
        return None
    entry = float(entry_bar["open"].iloc[0])
    stop = entry - float(GEX_RULES["s2_stop_range_mult"]) * float(row["range30"])
    flat = 1255 if row["last_bar"] < 1500 else 1555
    exit_at = min(1200, flat)  # 10:00 + s2_hist_exit_hours (2 h)
    path = entry_bar[entry_bar["hhmm"] < exit_at]
    exit_px = None
    hit = np.flatnonzero(path["low"].to_numpy() <= stop)
    if hit.size:
        exit_px = stop * (1.0 - STOP_EXTRA)  # stop fills first, 1 bp worse
    if exit_px is None:
        after = day[day["hhmm"] >= exit_at]
        exit_px = float(after["open"].iloc[0]) if not after.empty else float(day["close"].iloc[-1])
    return exit_px / entry - 1.0 - 2.0 * cost_side


def _trade_s3(day: pd.DataFrame, cost_side: float) -> float | None:
    entry_bar = day[day["hhmm"] >= 1530]
    if entry_bar.empty:
        return None
    entry = float(entry_bar["open"].iloc[0])
    exit_px = float(day[day["hhmm"] <= 1559]["close"].iloc[-1])
    return exit_px / entry - 1.0 - 2.0 * cost_side


def signals(table: pd.DataFrame, bars_by_day: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Entry flags per session for every rule and baseline (decision-time inputs only)."""
    t = table
    weak_open = t["r30"] <= -float(GEX_RULES["s2_sigma_mult"]) * t["sigma30"]
    up_at_330 = pd.Series(
        [
            (float(bars_by_day[s][bars_by_day[s]["hhmm"] < 1530]["close"].iloc[-1]) / pc - 1.0) > 0
            if s in bars_by_day and np.isfinite(pc) and (bars_by_day[s]["hhmm"] < 1530).any()
            else False
            for s, pc in zip(t["session"], t["prior_close"], strict=True)
        ],
        index=t.index,
    )
    full_day = t["last_bar"] >= 1559
    pos, neg = t["gex"] > 0, t["gex"] < 0
    return pd.DataFrame(
        {
            "s2": weak_open & pos,
            "s2_nogamma": weak_open,
            "s2_vix": weak_open & t["vix_calm"].fillna(False),
            "s2_rv": weak_open & t["rv_calm"].fillna(False),
            "s3": up_at_330 & neg & full_day,
            "s3_nogamma": up_at_330 & full_day,
            "s3_vix": up_at_330 & ~t["vix_calm"].fillna(True) & full_day,
            "s3_rv": up_at_330 & ~t["rv_calm"].fillna(True) & full_day,
        }
    ).fillna(False)


def daily_returns(
    table: pd.DataFrame,
    flags: pd.Series,
    bars_by_day: dict[str, pd.DataFrame],
    rule: str,
    slip: str,
) -> np.ndarray:
    c = us_equity("SPY").at(slip)
    side = c.half_spread_rate + c.slippage_rate + c.fee_rate
    out = np.zeros(len(table))
    for i, (session, on) in enumerate(zip(table["session"], flags, strict=True)):
        if not on or session not in bars_by_day:
            continue
        day = bars_by_day[session]
        r = _trade_s2(day, table.iloc[i], side) if rule == "s2" else _trade_s3(day, side)
        out[i] = 0.0 if r is None else r
    return out


def _sharpe(r: np.ndarray) -> float | None:
    sd = float(np.std(r, ddof=1)) if len(r) > 1 else 0.0
    return float(np.mean(r) / sd * math.sqrt(ANN)) if sd > 0 else None


def _paired_diff(a: np.ndarray, b: np.ndarray, block: int = 5, reps: int = 1000) -> dict:
    n = len(a)
    rng = np.random.default_rng(38)
    point = (_sharpe(a) or 0.0) - (_sharpe(b) or 0.0)
    diffs = []
    for _ in range(reps):
        starts = rng.integers(0, n, size=int(math.ceil(n / block)))
        idx = (starts[:, None] + np.arange(block)[None, :]).ravel()[:n] % n
        diffs.append((_sharpe(a[idx]) or 0.0) - (_sharpe(b[idx]) or 0.0))
    return {
        "point": point,
        "ci_low": float(np.quantile(diffs, 0.025)),
        "ci_high": float(np.quantile(diffs, 0.975)),
    }


def _random_baseline(r_all: np.ndarray, n_trades: int, draws: int = 1000) -> dict:
    """Sharpe of n_trades randomly chosen sessions of the no-gamma trade set."""
    candidates = np.flatnonzero(r_all != 0)
    if n_trades == 0 or len(candidates) < n_trades:
        return {"p_value": None, "n_candidates": int(len(candidates))}
    rng = np.random.default_rng(38)
    out = []
    for _ in range(draws):
        pick = np.zeros_like(r_all)
        chosen = rng.choice(candidates, size=n_trades, replace=False)
        pick[chosen] = r_all[chosen]
        out.append(_sharpe(pick) or 0.0)
    return {"sharpes": np.asarray(out), "n_candidates": int(len(candidates))}


RULES = {"s2": ("gex_open_reversal", "s2"), "s3": ("gex_lasthalf_momentum", "s3")}


def _holdout(n: int) -> np.ndarray:
    from flow_signals.backtest import holdout_mask
    from flow_signals.preregister import HOLDOUT_FRACTION

    return holdout_mask(n, HOLDOUT_FRACTION, embargo=int(GEX_RULES["embargo_sessions"]))


def _sim(r: np.ndarray, sessions: np.ndarray) -> SimResult:
    pnl = r * STARTING_EQUITY
    equity = STARTING_EQUITY + np.cumsum(pnl)
    peak = np.maximum.accumulate(np.concatenate(([STARTING_EQUITY], equity)))[1:]
    dd = float(np.max((peak - equity) / peak)) if len(equity) else 0.0
    return SimResult(
        gross_pnl=float(pnl.sum()),
        fees=0.0,
        spread_cost=0.0,
        slippage_cost=0.0,
        net_pnl=float(pnl.sum()),
        n_trades=int(np.count_nonzero(r)),
        turnover=float(2 * np.count_nonzero(r) / max(1, len(r))),
        max_drawdown=dd,
        daily_dates=[str(s) for s in sessions],
        daily_net=[float(x) for x in pnl],
        halted_days=0,
        n_days=len(r),
    )


def _by_year_share(r: np.ndarray, sessions: np.ndarray) -> float | None:
    years = pd.Series(r, index=pd.to_datetime(sessions)).groupby(lambda d: d.year).sum()
    total = float(years.sum())
    return float(years.max() / total) if total > 0 else None


def run(root: Path | None = None) -> list[dict[str, Any]]:
    base = root or DATA
    if not (base / "spy_1m.parquet").exists() or not (base / "intraday_context.parquet").exists():
        return []
    bars = pd.read_parquet(base / "spy_1m.parquet")
    bars = bars.assign(hhmm=_hhmm(bars["ts"]))
    table = session_table(bars, pd.read_parquet(base / "intraday_context.parquet"))
    table = table[table["gex"].notna()].reset_index(drop=True)
    by_day = {s: d for s, d in bars.groupby("session")}
    flags = signals(table, by_day)
    mask = _holdout(len(table))
    sessions = table["session"].to_numpy()
    reports: list[dict[str, Any]] = []
    for slip in ("1x", "2x"):
        rets = {
            name: daily_returns(table, flags[name], by_day, name[:2], slip)
            for name in flags.columns
        }
        for rule, (strategy, key) in RULES.items():
            reports.extend(_rule_reports(rule, strategy, key, rets, mask, sessions, slip))
    return reports


def _rule_reports(
    rule: str,
    strategy: str,
    key: str,
    rets: dict[str, np.ndarray],
    mask: np.ndarray,
    sessions: np.ndarray,
    slip: str,
) -> list[dict[str, Any]]:
    hold = {k: v[mask] for k, v in rets.items()}
    main = hold[key]
    rand = _random_baseline(hold[f"{key}_nogamma"], int(np.count_nonzero(main)))
    real = _sharpe(main) or 0.0
    p_rand = float(np.mean(rand["sharpes"] >= real)) if "sharpes" in rand else None
    out = []
    for variant in (key, f"{key}_nogamma", f"{key}_vix", f"{key}_rv"):
        r = hold[variant]
        sim = _sim(r, sessions[mask])
        extra: dict[str, Any] = {
            "variant": variant,
            "in_sample_sharpe": _sharpe(rets[variant][~mask]),
            "in_sample_trades": int(np.count_nonzero(rets[variant][~mask])),
            "by_year_max_share": _by_year_share(r, sessions[mask]),
        }
        if variant == key:
            extra["sharpe_minus_nogamma"] = _paired_diff(main, hold[f"{key}_nogamma"])
            extra["sharpe_minus_vix_gate"] = _paired_diff(main, hold[f"{key}_vix"])
            extra["random_entry_p"] = p_rand
            extra["random_entry_candidates"] = rand["n_candidates"]
        name = strategy if variant == key else f"{strategy}_{variant.split('_', 1)[1]}"
        out.append(_report(name, sim, slip, extra))
    return out


def _report(strategy: str, sim: SimResult, slip: str, extra: dict[str, Any]) -> dict[str, Any]:
    cost = us_equity("SPY").at(slip)
    report = build_report(
        run_id=f"{strategy.replace('_', '-')}-SPY-{cost.venue}-slip{slip}",
        strategy=strategy,
        cost=cost,
        risk=RiskLimits(starting_equity=STARTING_EQUITY),
        sim=sim,
        data_window={"start": sim.daily_dates[0], "end": sim.daily_dates[-1], "bar": "1m"},
        score=np.full(sim.n_days, np.nan),
        forward=np.full(sim.n_days, np.nan),
        ann_factor=ANN,
        assumptions={
            "research": True,
            "family": "gex_intraday",
            "symbol": "SPY",
            "slippage_multiplier": slip,
            "long_flat": True,
            "params_fit_on": "none; constants in preregister.GEX_RULES",
            "n_strategies_tried": trial_count(),
            "regime_source": "sign of prior-close SqueezeMetrics SPX GEX",
            "bars": "Alpaca SIP 1-minute, adjustment=all (free plan, history only)",
            "costs_note": "half-spread + slippage per side, both sides; stop fills 1 bp worse",
            "sizing": "1x notional per trade, flat between trades",
            **extra,
        },
    )
    report["assumptions"]["verdict"] = _verdict(report)
    return report
