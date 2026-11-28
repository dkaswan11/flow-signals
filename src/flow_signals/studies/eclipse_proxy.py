"""EclipseCharts proxy trials (docs/ECLIPSE.md, preregister.ECLIPSE_PROXY).

conf_tr_ha: confluence breakout (no gate) + "5-min Heikin-Ashi bar is green" as a mandatory
filter, walk-forward k choice exactly as studies/confluence.py, compared with the same
playbook without the filter. ha_color_1d: long the next daily bar when today's HA bar is
green, holdout = last 30%, vs buy-and-hold. Plus a diagnostic: how often HA colour "agrees
with the trend" (a centered MA slope that sees the future) vs how often it calls the next bar.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.backtest import holdout_mask, simulate
from flow_signals.costs import kraken_pro, us_equity
from flow_signals.features.heikin import ha_green, variant_green
from flow_signals.features.intraday import build_features
from flow_signals.intraday_backtest import prepare, run_backtest
from flow_signals.intraday_playbooks import Playbook, confluence_playbook
from flow_signals.metrics import block_bootstrap_ci
from flow_signals.preregister import CONFLUENCE, ECLIPSE_PROXY, STARTING_EQUITY, trial_count
from flow_signals.risk import RiskLimits
from flow_signals.studies.confluence_wf import (
    choose_k,
    daily_series,
    sim_from_trades,
    walk_forward_blocks,
)
from flow_signals.studies.kronos_keep import paired_edge
from flow_signals.validation import deflated_sharpe, return_moments

DATA = Path("data/processed")
CRYPTO = ("BTCUSDT", "ETHUSDT")
ANN_EQ = 252.0


def ha_playbook(k: int, variant: str = "ha") -> Playbook:
    """PB-TR at threshold k that also requires the variant's 5-min HA bar to be green."""
    base = confluence_playbook("tr", k)
    col = f"{variant}_green"

    def entry(row: Any, prev: Any) -> tuple[bool, int, dict]:
        ok, score, items = base.entry(row, prev)
        green = bool(row.get(col, False))
        return ok and green, score, {**items, col: green}

    return Playbook(f"conf_tr_{variant}_k{k}", "tr", base.window, entry, "tr")


def intraday_makers() -> dict[str, Any]:
    """The no-filter baseline plus one HA-filtered playbook per pre-registered variant."""
    makers: dict[str, Any] = {"conf_tr_nogate": lambda k: confluence_playbook("tr", k)}
    for v in ECLIPSE_PROXY["variants"]:
        makers[f"conf_tr_{v}"] = lambda k, v=v: ha_playbook(k, v)
    return makers


def _greens(frame: pd.DataFrame) -> dict[str, np.ndarray]:
    kw = {"sha_ema": int(ECLIPSE_PROXY["sha_ema"]), "trend_sma": int(ECLIPSE_PROXY["trend_sma"])}
    return {
        v: variant_green(v, frame["open"], frame["high"], frame["low"], frame["close"], **kw)
        for v in ECLIPSE_PROXY["variants"]
    }


def _sharpe(sim: Any) -> float | None:
    ci = block_bootstrap_ci(np.asarray(sim.daily_net, float), STARTING_EQUITY, ANN_EQ)
    return (
        None
        if ci is None
        else {"value": ci["value"], "ci_low": ci["ci_low"], "ci_high": ci["ci_high"]}
    )


def _cell(sim: Any) -> dict[str, Any]:
    return {
        "trades": sim.n_trades,
        "gross_pnl": round(sim.gross_pnl, 2),
        "net_pnl": round(sim.net_pnl, 2),
        "sharpe": _sharpe(sim),
    }


def build_prepared(base: Path) -> Any:
    """SPY 1-min bars -> scored 5-min rows with the HA variant colours. Heavy: run once."""
    bars = pd.read_parquet(base / "spy_1m.parquet")
    vixy = (
        pd.read_parquet(base / "vixy_1m.parquet") if (base / "vixy_1m.parquet").exists() else None
    )
    ctx_path = base / "intraday_context.parquet"
    ctx = pd.read_parquet(ctx_path) if ctx_path.exists() else None
    feats = build_features(bars, vixy)
    for v, green in _greens(feats).items():
        feats[f"{v}_green"] = green
    prepared = prepare(bars, feats, ctx)
    del bars, feats
    return prepared


def intraday(base: Path, prepared: Any = None) -> dict[str, Any]:
    prepared = prepared if prepared is not None else build_prepared(base)
    sessions = [sd.session for sd in prepared.sessions]
    span = [
        s
        for s in sessions
        if CONFLUENCE["walk_forward_train_start"] <= s <= CONFLUENCE["walk_forward_end"]
    ]
    lo, hi = CONFLUENCE["holdout"]
    hold = [s for s in sessions if lo <= s <= hi]
    blocks = walk_forward_blocks(sessions, CONFLUENCE)
    oos = [s for b in blocks for s in b["test"]]
    grid = tuple(int(k) for k in CONFLUENCE["k_grid"])
    out: dict[str, Any] = {"walk_forward": {}, "holdout": {}}
    for slip in ("1x", "2x"):
        cost = us_equity("SPY").at(slip)
        makers = intraday_makers()
        series: dict[str, np.ndarray] = {}
        for name, make in makers.items():
            runs = {
                k: run_backtest(prepared, make(k), cost, gate_name="nogate", sessions=span)
                for k in grid
            }
            daily = {k: daily_series(r.daily) for k, r in runs.items()}
            picks = [choose_k(daily, b["train"], grid) for b in blocks]
            trades = [
                t
                for b, k in zip(blocks, picks, strict=True)
                for t in runs[k].trades
                if t["session"] in set(b["test"])
            ]
            sim = sim_from_trades(trades, oos, STARTING_EQUITY)
            series[name] = np.asarray(sim.daily_net, float) / STARTING_EQUITY
            out["walk_forward"][f"{name}.{slip}"] = {**_cell(sim), "k_picks": picks}
            final_k = choose_k(daily, span[:-1], grid)
            res = run_backtest(prepared, make(final_k), cost, gate_name="nogate", sessions=hold)
            out["holdout"][f"{name}.{slip}"] = {
                **_cell(sim_from_trades(res.trades, hold, STARTING_EQUITY)),
                "k": final_k,
            }
        if slip == "1x":
            edge_rule = {"block": 5, "reps": 2000, "ci_level": 0.95}
            moments = {n: return_moments(s) for n, s in series.items()}
            var = float(np.var([m["sr"] for m in moments.values()], ddof=1))
            for v in ECLIPSE_PROXY["variants"]:
                name = f"conf_tr_{v}"
                out["walk_forward"][f"{name}_minus_nogate.1x"] = paired_edge(
                    series[name], series["conf_tr_nogate"], ANN_EQ, edge_rule
                )
                m = moments[name]
                out["walk_forward"][f"dsr_{name}.1x"] = deflated_sharpe(
                    m["sr"], trial_count(), var, m["skew"], m["kurtosis"], m["n"]
                )
    out["span"] = {"oos": [oos[0], oos[-1]], "holdout": [hold[0], hold[-1]] if hold else None}
    return out


def _daily_bars(base: Path, symbol: str) -> pd.DataFrame:
    if symbol in CRYPTO:
        frame = pd.read_parquet(base / "crypto_1d.parquet")
        return frame[frame["symbol"] == symbol].sort_values("date").reset_index(drop=True)
    bars = pd.read_parquet(base / "us_equity_1d.parquet")
    part = bars[bars["symbol"] == symbol].sort_values("date").reset_index(drop=True)
    return part.assign(pnl_open=part["tr_open"])


def diagnostic(frame: pd.DataFrame, green: np.ndarray | None = None) -> dict[str, float]:
    """Agreement with a look-ahead trend label vs next-bar direction, same HA colour."""
    if green is None:
        green = ha_green(frame["open"], frame["high"], frame["low"], frame["close"])
    close = frame["close"].to_numpy(float)
    w = int(ECLIPSE_PROXY["trend_label_window"])
    centered = pd.Series(close).rolling(w, center=True).mean().diff().to_numpy()  # sees the future
    nxt = np.concatenate((close[1:] / close[:-1] - 1.0, [np.nan]))
    ok_t, ok_n = np.isfinite(centered), np.isfinite(nxt)
    return {
        "agree_with_trend": float(np.mean(green[ok_t] == (centered[ok_t] > 0))),
        "next_bar_hit": float(np.mean(green[ok_n] == (nxt[ok_n] > 0))),
        "next_bar_up_base_rate": float(np.mean(nxt[ok_n] > 0)),
    }


def _daily_cell(
    pnl_open: np.ndarray, dates: np.ndarray, target: np.ndarray, cost: Any, ann: float
) -> dict:
    sim = simulate(
        pnl_open, dates, target, cost, RiskLimits(starting_equity=STARTING_EQUITY), long_flat=True
    )
    ci = block_bootstrap_ci(np.asarray(sim.daily_net, float), STARTING_EQUITY, ann)
    return {
        "trades": sim.n_trades,
        "net_pnl": round(sim.net_pnl, 2),
        "exposure": round(float(np.mean(target)), 3),
        "sharpe": None if ci is None else round(ci["value"], 3),
        "ci": None if ci is None else [round(ci["ci_low"], 3), round(ci["ci_high"], 3)],
    }


def daily(base: Path) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for symbol in ("BTCUSDT", "ETHUSDT", "SPY", "QQQ"):
        frame = _daily_bars(base, symbol)
        pnl_open = frame.get("pnl_open", frame["open"]).to_numpy(float)
        dates = frame["date"].to_numpy()
        mask = holdout_mask(len(frame), float(ECLIPSE_PROXY["daily_holdout_fraction"]), 5)
        start = int(np.argmax(mask))
        cost = (kraken_pro() if symbol in CRYPTO else us_equity(symbol)).at("1x")
        ann = 365.0 if symbol in CRYPTO else ANN_EQ
        greens = _greens(frame)
        bh = _daily_cell(pnl_open[start:], dates[start:], np.ones(len(frame) - start), cost, ann)
        row: dict[str, Any] = {
            "holdout": [str(dates[start]), str(dates[-1])],
            "venue": cost.venue,
            "buy_hold": bh,
        }
        for v, green in greens.items():
            cell = _daily_cell(
                pnl_open[start:], dates[start:], green.astype(float)[start:], cost, ann
            )
            edge = (cell["sharpe"] if cell["sharpe"] is not None else -9.0) - (bh["sharpe"] or 0.0)
            ok = edge >= float(ECLIPSE_PROXY["daily_min_edge_vs_bh"])
            row[f"{v}_color_1d"] = {
                **cell,
                "edge_vs_bh": round(edge, 3),
                "verdict": "GO" if ok else "NO-GO",
            }
            row[f"diagnostic_{v}"] = diagnostic(frame, green)
        out[symbol] = row
    return out


def main() -> None:
    which = set(__import__("sys").argv[1:]) or {"daily", "intraday"}
    path = Path("reports/eclipse_proxy.json")
    out = json.loads(path.read_text()) if path.exists() else {}
    out["n_strategies_tried"] = trial_count()
    if "daily" in which:
        out["daily"] = daily(DATA)
    if "intraday" in which:
        out["intraday"] = intraday(DATA)
    path.write_text(json.dumps(out, indent=2, default=float), encoding="utf-8")
    print(
        json.dumps({k: v for k, v in out.items() if k != "intraday"}, indent=1, default=float)[
            :3000
        ]
    )


if __name__ == "__main__":
    main()
