"""Fixed-notional position backtest.

A decision at the close of bar j is filled at the open of bar j+1 and earns
the open-to-open move from j+1 to j+2. The reference open is treated as the
mid. Costs are charged on absolute position change, including a terminal
flatten at the last open. The target array is an input; studies must build it
from data timestamped at or before the decision close.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from flow_signals.costs import CostSchedule
from flow_signals.risk import RiskLimits


@dataclass
class SimResult:
    gross_pnl: float
    fees: float
    spread_cost: float
    slippage_cost: float
    net_pnl: float
    n_trades: int
    turnover: float
    max_drawdown: float
    daily_dates: list[str] = field(default_factory=list)
    daily_net: list[float] = field(default_factory=list)
    halted_days: int = 0
    n_days: int = 0


def holdout_mask(n: int, holdout_fraction: float, embargo: int) -> np.ndarray:
    """True on the trailing holdout, after an embargo gap past the cut."""

    if n <= 0:
        return np.zeros(0, dtype=bool)
    cut = int(n * (1.0 - holdout_fraction))
    start = min(n, cut + max(embargo, 0))
    mask = np.zeros(n, dtype=bool)
    mask[start:] = True
    return mask


def forward_open_return(open_px: np.ndarray, horizon: int) -> np.ndarray:
    """Return from open[j+1] to open[j+1+horizon], aligned to decision index j."""

    px = np.asarray(open_px, dtype=float)
    n = len(px)
    out = np.full(n, np.nan)
    if horizon < 1 or n < horizon + 2:
        return out
    j = np.arange(0, n - horizon - 1)
    entry = px[j + 1]
    exit_px = px[j + 1 + horizon]
    ok = (entry > 0) & np.isfinite(entry) & np.isfinite(exit_px)
    out[j[ok]] = exit_px[ok] / entry[ok] - 1.0
    return out


def simulate(
    open_px: np.ndarray,
    dates: np.ndarray,
    target: np.ndarray,
    cost: CostSchedule,
    risk: RiskLimits,
    *,
    long_flat: bool,
) -> SimResult:
    px = np.asarray(open_px, dtype=float)
    desired_in = np.asarray(target, dtype=float)
    days = np.asarray(dates)
    n = len(px)
    if len(desired_in) != n or len(days) != n:
        raise ValueError("open, dates, and target must share a length")
    if n < 3:
        raise ValueError("need at least 3 bars")
    if np.any(~np.isfinite(px)) or np.any(px <= 0):
        raise ValueError("opens must be finite and positive")

    equity0 = risk.starting_equity
    loss_line = -risk.daily_loss_dollars
    pos = 0.0
    gross = fees = spread = slip = 0.0
    n_trades = 0
    halted_days = 0
    cum = 0.0
    peak = equity0
    max_dd = 0.0
    daily: dict[str, float] = {}
    day_pnl = 0.0
    halted = False
    cur_day: str | None = None
    total_turn = 0.0

    def book(day: str, delta: float, *, gross_pnl: bool) -> None:
        nonlocal gross, cum, day_pnl, peak, max_dd
        if gross_pnl:
            gross += delta
        cum += delta
        day_pnl += delta
        daily[day] = daily.get(day, 0.0) + delta
        equity = equity0 + cum
        if equity > peak:
            peak = equity
        if peak > 0:
            max_dd = max(max_dd, (peak - equity) / peak)

    def rebalance(day: str, desired: float) -> None:
        nonlocal pos, fees, spread, slip, n_trades, total_turn
        turn = abs(desired - pos)
        total_turn += turn
        if turn > 1e-12:
            n_trades += 1
            fee_c = turn * cost.fee_rate * equity0
            spr_c = turn * cost.half_spread_rate * equity0
            sl_c = turn * cost.slippage_rate * equity0
            fees += fee_c
            spread += spr_c
            slip += sl_c
            book(day, -(fee_c + spr_c + sl_c), gross_pnl=False)
        pos = desired

    for i in range(1, n - 1):
        day = str(days[i])
        if day != cur_day:
            cur_day = day
            day_pnl = 0.0
            halted = False
        raw = 0.0 if halted or risk.kill_switch else float(desired_in[i - 1])
        desired = risk.clip_position(raw, long_flat=long_flat)
        rebalance(day, desired)
        mret = px[i + 1] / px[i] - 1.0
        book(day, desired * mret * equity0, gross_pnl=True)
        if day_pnl <= loss_line:
            if not halted:
                halted_days += 1
            halted = True

    if abs(pos) > 1e-12:
        rebalance(str(days[n - 1]), 0.0)

    ordered = list(daily.items())
    n_days = len(ordered)
    return SimResult(
        gross_pnl=gross,
        fees=fees,
        spread_cost=spread,
        slippage_cost=slip,
        net_pnl=gross - fees - spread - slip,
        n_trades=n_trades,
        turnover=(total_turn / n_days) if n_days else 0.0,
        max_drawdown=max_dd,
        daily_dates=[d for d, _ in ordered],
        daily_net=[v for _, v in ordered],
        halted_days=halted_days,
        n_days=n_days,
    )
