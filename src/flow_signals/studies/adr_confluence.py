"""ADR as a 7th PB-MR confluence on SPY (preregister_adr.CONFLUENCE_ADR, docs/ADR.md).

    python -m flow_signals.studies.adr_confluence   ->  reports/adr_confluence.json

ADR (2SD, candle-signed delta) runs on SPY 1-minute regular-hours bars with the day reset at
each session. A long confirmed on any 1-minute bar inside a 5-minute decision bar sets
`adr_long` on that row. PB-MR+ADR counts it as one more equal-weight item. k is picked per
anchored walk-forward train window from {4, 5} exactly as PB-MR is, and PB-MR without the
item is rerun the same way as the comparison. Holdout run once.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.costs import us_equity
from flow_signals.features.intraday import build_features, prepare_1m
from flow_signals.intraday_backtest import Prepared, prepare, run_backtest
from flow_signals.intraday_playbooks import Playbook, confluence_playbook
from flow_signals.preregister import CONFLUENCE, STARTING_EQUITY
from flow_signals.preregister_adr import ADR, CONFLUENCE_ADR, N_TRIALS
from flow_signals.signals import adr
from flow_signals.studies import adr_trades as at
from flow_signals.studies.confluence_wf import (
    choose_k,
    daily_series,
    sharpe_of,
    sim_from_trades,
    walk_forward_blocks,
)

DATA = Path("data/processed")


def adr_long_rows(bars: pd.DataFrame) -> pd.DataFrame:
    """(session, slot, adr_long) for every 5-minute decision bar."""

    m1 = prepare_1m(bars)
    ts = np.asarray(pd.to_datetime(m1["ts"], utc=True).astype("int64"))
    ts_ms = ts // (10**6 if ts.max() > 10**15 else 1)
    day = pd.factorize(m1["session"])[0]
    o, h, lo, c, v = (
        m1[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close", "volume")
    )
    out = adr.compute(
        ts_ms,
        o,
        h,
        lo,
        c,
        v,
        adr.tv_delta(o, c, v),
        ADR,
        day=day,
        session=np.ones(len(c), dtype=bool),
    )
    minutes = int(CONFLUENCE["bar_minutes"])
    frame = pd.DataFrame(
        {
            "session": m1["session"].to_numpy(),
            "slot": m1["mod"].to_numpy(dtype=int) // minutes,
            "adr_long": out.signal == 1,
        }
    )
    return frame.groupby(["session", "slot"], as_index=False)["adr_long"].any()


def mr_adr_playbook(k: int) -> Playbook:
    def entry(row: Any, _prev: Any) -> tuple[bool, int, dict]:
        extra = bool(row.get("adr_long", False))
        score = int(row["mr_score"]) + int(extra)
        return score >= k, score, {**dict(row["mr_items"]), "adr_long": extra}

    window = CONFLUENCE["mr_window"]
    return Playbook(f"conf_mr_adr_k{k}", "mr", tuple(window), entry, "mr")


def _load(root: Path) -> tuple[pd.DataFrame, Prepared, dict[str, Any]]:
    bars = pd.read_parquet(root / "spy_1m.parquet")
    vixy = (
        pd.read_parquet(root / "vixy_1m.parquet") if (root / "vixy_1m.parquet").exists() else None
    )
    feats = build_features(bars, vixy)
    flags = adr_long_rows(bars)
    feats = feats.merge(flags, on=["session", "slot"], how="left")
    feats["adr_long"] = feats["adr_long"].fillna(False).astype(bool)
    ctx = (
        pd.read_parquet(root / "intraday_context.parquet")
        if (root / "intraday_context.parquet").exists()
        else None
    )
    notes = {"adr_long_rows": int(feats["adr_long"].sum()), "rows": len(feats)}
    return bars, prepare(bars, feats, ctx), notes


def _wf(prepared: Prepared, make, blocks, span, holdout, cost) -> dict[str, Any]:  # noqa: ANN001
    grid = tuple(int(k) for k in CONFLUENCE_ADR["k_grid"])
    gate = str(CONFLUENCE_ADR["gate"])
    runs = {k: run_backtest(prepared, make(k), cost, gate_name=gate, sessions=span) for k in grid}
    daily = {k: daily_series(runs[k].daily) for k in grid}
    picks = [choose_k(daily, b["train"], grid) for b in blocks]
    oos = [s for b in blocks for s in b["test"]]
    trades = [
        t
        for b, k in zip(blocks, picks, strict=True)
        for t in runs[k].trades
        if t["session"] in set(b["test"])
    ]
    wf = sim_from_trades(trades, oos, STARTING_EQUITY)
    fixed = {k: sim_from_trades(runs[k].trades, oos, STARTING_EQUITY) for k in grid}
    final_k = choose_k(daily, span[:-1], grid)
    hold = run_backtest(prepared, make(final_k), cost, gate_name=gate, sessions=holdout)
    hsim = sim_from_trades(hold.trades, holdout, STARTING_EQUITY)
    return {
        "wf": wf,
        "fixed": fixed,
        "picks": picks,
        "final_k": final_k,
        "holdout": hsim,
        "oos_days": oos,
    }


def _summ(sim) -> dict[str, Any]:  # noqa: ANN001
    return {
        "trades": sim.n_trades,
        "net_pnl": round(sim.net_pnl, 2),
        "gross_pnl": round(sim.gross_pnl, 2),
        "sharpe": sharpe_of(sim),
        "max_dd": round(sim.max_drawdown, 4),
    }


def run(root: Path = DATA, family_srs: list[float] | None = None) -> dict[str, Any]:
    bars, prepared, notes = _load(root)
    sessions = [sd.session for sd in prepared.sessions]
    blocks = walk_forward_blocks(sessions, CONFLUENCE)
    lo, hi = str(CONFLUENCE["walk_forward_train_start"]), str(CONFLUENCE["walk_forward_end"])
    span = [s for s in sessions if lo <= s <= hi]
    h_lo, h_hi = CONFLUENCE["holdout"]
    holdout = [s for s in sessions if h_lo <= s <= h_hi]
    out: dict[str, Any] = {"notes": notes, "n_trials": N_TRIALS}
    for slip in ("1x", "2x"):
        cost = us_equity("SPY").at(slip)
        with_adr = _wf(prepared, mr_adr_playbook, blocks, span, holdout, cost)
        without = _wf(prepared, lambda k: confluence_playbook("mr", k), blocks, span, holdout, cost)
        srs = list(family_srs or [])
        rets = {
            k: pd.Series(np.asarray(s.daily_net) / STARTING_EQUITY)
            for k, s in with_adr["fixed"].items()
        }
        srs += [at.per_period_sharpe(r) for r in rets.values()]
        wf_ret = pd.Series(np.asarray(with_adr["wf"].daily_net) / STARTING_EQUITY)
        res = {
            "mr_adr": {
                "wf_oos": _summ(with_adr["wf"]),
                "picks": with_adr["picks"],
                "final_k": with_adr["final_k"],
                "holdout": _summ(with_adr["holdout"]),
                "fixed_k_oos": {k: _summ(s) for k, s in with_adr["fixed"].items()},
                "dsr_wf_oos": at.dsr(wf_ret, srs, N_TRIALS),
            },
            "mr_without": {
                "wf_oos": _summ(without["wf"]),
                "final_k": without["final_k"],
                "holdout": _summ(without["holdout"]),
            },
        }
        ha, hb = res["mr_adr"]["holdout"]["sharpe"], res["mr_without"]["holdout"]["sharpe"]
        res["checks"] = {
            "holdout_sharpe_above_without": ha is not None and hb is not None and ha > hb,
            "holdout_sharpe_positive": ha is not None and ha > 0,
            "wf_dsr": (res["mr_adr"]["dsr_wf_oos"] or 0.0) >= 0.95,
        }
        res["pass"] = all(res["checks"].values())
        out[slip] = res
    out["verdict"] = "PASS" if out["1x"]["pass"] else "FAIL"
    return out


def main() -> None:
    family = None
    path = Path("reports/adr.json")
    if path.exists():
        family = json.loads(path.read_text(encoding="utf-8"))["verdict"]["family_per_day_sharpes"]
    report = run(family_srs=family)
    Path("reports").mkdir(exist_ok=True)
    Path("reports/adr_confluence.json").write_text(
        json.dumps(report, indent=1, default=float), encoding="utf-8"
    )
    print(json.dumps(report, indent=1, default=float))


if __name__ == "__main__":
    main()
