"""Walk-forward plumbing for the confluence study: blocks, k selection, result slices."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.backtest import SimResult, simulate
from flow_signals.costs import CostSchedule
from flow_signals.metrics import sharpe_ratio
from flow_signals.preregister import STARTING_EQUITY
from flow_signals.risk import RiskLimits

ANN = 252.0
WF_EMBARGO_SESSIONS = 1  # spec 4.6: "1-day embargo between train and test"


def walk_forward_blocks(sessions: Sequence[str], params: Mapping[str, Any]) -> list[dict]:
    """Anchored blocks: train from walk_forward_train_start up to the block start (less the
    embargo), test `walk_forward_step_months` months, through walk_forward_end."""

    ordered = sorted(sessions)
    start = str(params["walk_forward_train_start"])
    end = str(params["walk_forward_end"])
    step = pd.DateOffset(months=int(params["walk_forward_step_months"]))
    lo = pd.Timestamp(params["walk_forward_first_test"])
    blocks = []
    while lo.strftime("%Y-%m-%d") <= end:
        hi = lo + step
        a, b = lo.strftime("%Y-%m-%d"), hi.strftime("%Y-%m-%d")
        test = [s for s in ordered if a <= s < b and s <= end]
        train = [s for s in ordered if start <= s < a]
        train = train[: max(len(train) - WF_EMBARGO_SESSIONS, 0)]
        if test and train:
            blocks.append({"test_start": a, "test_end": test[-1], "train": train, "test": test})
        lo = hi
    return blocks


def daily_series(daily: pd.DataFrame) -> pd.Series:
    return daily.set_index("session")["net_pnl"].astype(float)


def net_sharpe(daily: pd.Series, sessions: Sequence[str]) -> float:
    r = daily.reindex(list(sessions)).fillna(0.0).to_numpy() / STARTING_EQUITY
    value = sharpe_ratio(r, ANN)
    return float("-inf") if value is None else value


def choose_k(daily_by_k: Mapping[int, pd.Series], train: Sequence[str], k_grid: Sequence) -> int:
    """Highest train net Sharpe; ties and no-trade windows keep the first k of the grid."""

    best_k, best = int(k_grid[0]), float("-inf")
    for k in k_grid:
        value = net_sharpe(daily_by_k[int(k)], train)
        if value > best:
            best_k, best = int(k), value
    return best_k


def sim_from_trades(trades: Sequence[dict], sessions: Sequence[str], equity0: float) -> SimResult:
    """SimResult for a set of sessions from intraday trade records (all flat overnight).

    Drawdown is on end-of-day equity; turnover is traded notional / equity / day.
    """

    keep = set(sessions)
    rows = [t for t in trades if t["session"] in keep]
    daily = dict.fromkeys(sessions, 0.0)
    for t in rows:
        daily[t["session"]] += t["net_pnl"]
    net = np.asarray(list(daily.values()), dtype=float)
    equity = equity0 + np.cumsum(net)
    peak = np.maximum.accumulate(np.concatenate(([equity0], equity)))[1:]
    max_dd = float(np.max((peak - equity) / peak)) if len(net) else 0.0
    notional = sum(t["shares"] * (t["entry_px"] + t["exit_px"]) for t in rows)
    fees, spread, slip = (sum(t[k] for t in rows) for k in ("fees", "spread", "slippage"))
    gross = sum(t["gross_pnl"] for t in rows)
    return SimResult(
        gross_pnl=gross,
        fees=fees,
        spread_cost=spread,
        slippage_cost=slip,
        net_pnl=gross - fees - spread - slip,
        n_trades=len(rows),
        turnover=notional / equity0 / len(net) if len(net) else 0.0,
        max_drawdown=max(max_dd, 0.0),
        daily_dates=list(daily),
        daily_net=net.tolist(),
        halted_days=0,
        n_days=len(net),
    )


def by_year(sim: SimResult) -> dict[str, float]:
    out: dict[str, float] = {}
    for day, pnl in zip(sim.daily_dates, sim.daily_net, strict=True):
        out[day[:4]] = out.get(day[:4], 0.0) + float(pnl)
    total = sum(out.values())
    share = {y: (v / total if total else None) for y, v in out.items()}
    return {"pnl": {y: round(v, 6) for y, v in out.items()}, "share_of_total": share}


def session_opens(bars_1m: pd.DataFrame) -> pd.DataFrame:
    ordered = bars_1m.sort_values("ts")
    day = ordered.groupby("session", sort=True)["open"].first().reset_index()
    return day.rename(columns={"session": "date"})


def buy_hold_sim(opens: pd.DataFrame, sessions: Sequence[str], cost: CostSchedule) -> SimResult:
    """Daily buy-and-hold SPY: long from the first open after the first session, open-to-open."""

    part = opens[opens["date"].isin(set(sessions))].reset_index(drop=True)
    risk = RiskLimits(starting_equity=STARTING_EQUITY)
    return simulate(
        part["open"].to_numpy(dtype=float),
        part["date"].to_numpy(),
        np.ones(len(part)),
        cost,
        risk,
        long_flat=True,
    )


def sharpe_of(sim: SimResult) -> float | None:
    return sharpe_ratio(np.asarray(sim.daily_net, dtype=float) / STARTING_EQUITY, ANN)
