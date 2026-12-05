"""ADD as a 7th PB-MR confluence on SPY (preregister_add.CONFLUENCE_ADD, docs/ADR.md).

    python -m flow_signals.studies.add_confluence   ->  reports/add_confluence.json

The ADR confluence trial (studies/adr_confluence.py) with the item swapped: ADD v4.0
(candle-signed delta, author defaults, tick 0.01) on SPY 1-minute regular-hours bars, the day
reset at each session. A long confirmed on any 1-minute bar inside a 5-minute decision bar
sets `add_long`. Same walk-forward, k grid {4, 5}, gate and holdout; holdout run once.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.costs import us_equity
from flow_signals.features.intraday import build_features, prepare_1m
from flow_signals.intraday_backtest import Prepared, prepare
from flow_signals.intraday_playbooks import Playbook, confluence_playbook
from flow_signals.preregister import CONFLUENCE, STARTING_EQUITY
from flow_signals.preregister_add import ADD, CONFLUENCE_ADD, N_TRIALS, TICK
from flow_signals.signals import add
from flow_signals.studies import adr_trades as at
from flow_signals.studies.adr_confluence import _summ, _wf
from flow_signals.studies.confluence_wf import walk_forward_blocks

DATA = Path("data/processed")


def add_long_rows(bars: pd.DataFrame) -> pd.DataFrame:
    """(session, slot, add_long) for every 5-minute decision bar."""

    m1 = prepare_1m(bars)
    ts = np.asarray(pd.to_datetime(m1["ts"], utc=True).astype("int64"))
    ts_ms = ts // (10**6 if ts.max() > 10**15 else 1)
    day = pd.factorize(m1["session"])[0]
    o, h, lo, c, v = (
        m1[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close", "volume")
    )
    out = add.compute(
        ts_ms,
        o,
        h,
        lo,
        c,
        v,
        add.tv_delta(o, c, v),
        TICK["SPY"],
        ADD,
        day=day,
        session=np.ones(len(c), dtype=bool),
    )
    minutes = int(CONFLUENCE["bar_minutes"])
    frame = pd.DataFrame(
        {
            "session": m1["session"].to_numpy(),
            "slot": m1["mod"].to_numpy(dtype=int) // minutes,
            "add_long": out.signal == 1,
        }
    )
    return frame.groupby(["session", "slot"], as_index=False)["add_long"].any()


def mr_add_playbook(k: int) -> Playbook:
    def entry(row: Any, _prev: Any) -> tuple[bool, int, dict]:
        extra = bool(row.get("add_long", False))
        score = int(row["mr_score"]) + int(extra)
        return score >= k, score, {**dict(row["mr_items"]), "add_long": extra}

    window = CONFLUENCE["mr_window"]
    return Playbook(f"conf_mr_add_k{k}", "mr", tuple(window), entry, "mr")


def _load(root: Path) -> tuple[Prepared, dict[str, Any]]:
    bars = pd.read_parquet(root / "spy_1m.parquet")
    vixy_path = root / "vixy_1m.parquet"
    vixy = pd.read_parquet(vixy_path) if vixy_path.exists() else None
    feats = build_features(bars, vixy)
    feats = feats.merge(add_long_rows(bars), on=["session", "slot"], how="left")
    feats["add_long"] = feats["add_long"].fillna(False).astype(bool)
    ctx_path = root / "intraday_context.parquet"
    ctx = pd.read_parquet(ctx_path) if ctx_path.exists() else None
    notes = {"add_long_rows": int(feats["add_long"].sum()), "rows": len(feats)}
    return prepare(bars, feats, ctx), notes


def run(root: Path = DATA, family_srs: list[float] | None = None) -> dict[str, Any]:
    prepared, notes = _load(root)
    sessions = [sd.session for sd in prepared.sessions]
    blocks = walk_forward_blocks(sessions, CONFLUENCE)
    lo, hi = str(CONFLUENCE["walk_forward_train_start"]), str(CONFLUENCE["walk_forward_end"])
    span = [s for s in sessions if lo <= s <= hi]
    h_lo, h_hi = CONFLUENCE["holdout"]
    holdout = [s for s in sessions if h_lo <= s <= h_hi]
    assert CONFLUENCE_ADD["gate"] == "nogate" and tuple(CONFLUENCE_ADD["k_grid"]) == (4, 5)
    out: dict[str, Any] = {"notes": notes, "n_trials": N_TRIALS}
    for slip in ("1x", "2x"):
        cost = us_equity("SPY").at(slip)
        with_add = _wf(prepared, mr_add_playbook, blocks, span, holdout, cost)
        without = _wf(prepared, lambda k: confluence_playbook("mr", k), blocks, span, holdout, cost)
        srs = list(family_srs or [])
        rets = {
            k: pd.Series(np.asarray(s.daily_net) / STARTING_EQUITY)
            for k, s in with_add["fixed"].items()
        }
        srs += [at.per_period_sharpe(r) for r in rets.values()]
        wf_ret = pd.Series(np.asarray(with_add["wf"].daily_net) / STARTING_EQUITY)
        res = {
            "mr_add": {
                "wf_oos": _summ(with_add["wf"]),
                "picks": with_add["picks"],
                "final_k": with_add["final_k"],
                "holdout": _summ(with_add["holdout"]),
                "fixed_k_oos": {k: _summ(s) for k, s in with_add["fixed"].items()},
                "dsr_wf_oos": at.dsr(wf_ret, srs, N_TRIALS),
            },
            "mr_without": {
                "wf_oos": _summ(without["wf"]),
                "final_k": without["final_k"],
                "holdout": _summ(without["holdout"]),
            },
        }
        ha, hb = res["mr_add"]["holdout"]["sharpe"], res["mr_without"]["holdout"]["sharpe"]
        res["checks"] = {
            "holdout_sharpe_above_without": ha is not None and hb is not None and ha > hb,
            "holdout_sharpe_positive": ha is not None and ha > 0,
            "wf_dsr": (res["mr_add"]["dsr_wf_oos"] or 0.0) >= 0.95,
        }
        res["pass"] = all(res["checks"].values())
        out[slip] = res
    out["verdict"] = "PASS" if out["1x"]["pass"] else "FAIL"
    return out


def main() -> None:
    family = None
    path = Path("reports/add.json")
    if path.exists():
        family = json.loads(path.read_text(encoding="utf-8"))["verdict"]["family_per_day_sharpes"]
    report = run(family_srs=family)
    Path("reports").mkdir(exist_ok=True)
    Path("reports/add_confluence.json").write_text(
        json.dumps(report, indent=1, default=float), encoding="utf-8"
    )
    print(json.dumps(report, indent=1, default=float))


if __name__ == "__main__":
    main()
