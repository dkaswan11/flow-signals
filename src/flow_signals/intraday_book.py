"""Accounting and risk state for the intraday event loop: fills, costs, loss limits."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from flow_signals.backtest import SimResult
from flow_signals.costs import CostSchedule
from flow_signals.preregister import MAX_POSITION


@dataclass
class Position:
    playbook: str
    entry_decision_ts: Any
    entry_ts: Any
    entry_mod: int
    entry_px: float
    shares: float
    stop: float
    target: float
    risk_per_share: float
    score: int
    items: dict
    size_mult: float
    scan_from: int
    entry_costs: dict = field(default_factory=dict)


def _week(session: str) -> tuple[int, int]:
    iso = dt.date.fromisoformat(session).isocalendar()
    return iso[0], iso[1]


class Book:
    """Realized equity, per-day / per-week loss state and the trade log."""

    def __init__(self, equity0: float, cost: CostSchedule, params: Mapping[str, Any]) -> None:
        self.equity0 = equity0
        self.cost = cost
        self.params = params
        self.position: Position | None = None
        self.trades: list[dict] = []
        self.daily: dict[str, float] = {}
        self.realized = 0.0
        self.totals = {"gross": 0.0, "fees": 0.0, "spread": 0.0, "slippage": 0.0, "turn": 0.0}
        self.peak = equity0
        self.max_dd = 0.0
        self.halted_days = 0
        self.paused_sessions = 0
        self.week: tuple[int, int] | None = None
        self.session = ""

    @property
    def equity(self) -> float:
        return self.equity0 + self.realized

    def start_session(self, session: str) -> None:
        self.session = session
        self.day_start = self.equity
        self.day_pnl = 0.0
        self.entries = 0
        self.halted = False
        week = _week(session)
        if week != self.week:
            self.week = week
            self.week_start = self.equity
            self.week_pnl = 0.0
            self.paused = False
        if self.paused:
            self.paused_sessions += 1

    def end_session(self) -> None:
        self.daily[self.session] = self.day_pnl

    def can_enter(self) -> bool:
        max_entries = int(self.params["max_entries_per_day"])
        return (
            self.position is None
            and self.entries < max_entries
            and not self.halted
            and not self.paused
        )

    def shares_for(self, close: float, dist: float, mult: float) -> float:
        """Risk fraction of equity over the stop distance, capped at MAX_POSITION x equity."""

        risk = float(self.params["risk_per_trade_frac"]) * self.equity * mult
        cap = MAX_POSITION * self.equity / close
        return max(0.0, min(risk / dist, cap))

    def _charge(self, notional: float) -> dict[str, float]:
        parts = {
            "fees": notional * self.cost.fee_rate + self.cost.commission,
            "spread": notional * self.cost.half_spread_rate,
            "slippage": notional * self.cost.slippage_rate,
        }
        for key, value in parts.items():
            self.totals[key] += value
        self.totals["turn"] += notional
        self._book(-sum(parts.values()))
        return parts

    def _book(self, delta: float) -> None:
        self.realized += delta
        self.day_pnl += delta
        self.week_pnl += delta
        self.peak = max(self.peak, self.equity)
        if self.peak > 0:
            self.max_dd = max(self.max_dd, (self.peak - self.equity) / self.peak)

    def open_position(self, pos: Position) -> None:
        pos.entry_costs = self._charge(pos.shares * pos.entry_px)
        self.position = pos
        self.entries += 1

    def close_position(self, session: str, ts: Any, px: float, reason: str, decided: Any) -> None:
        pos = self.position
        assert pos is not None
        gross = pos.shares * (px - pos.entry_px)
        self.totals["gross"] += gross
        self._book(gross)
        exit_costs = self._charge(pos.shares * px)
        costs = {k: pos.entry_costs[k] + exit_costs[k] for k in exit_costs}
        self.trades.append(_trade_record(session, pos, ts, px, reason, decided, gross, costs))
        self.position = None

    def check_limits(self, mark_px: float) -> bool:
        """Mark to market; set the daily halt / weekly pause. True when either is on."""

        open_pnl = 0.0
        if self.position is not None:
            open_pnl = self.position.shares * (mark_px - self.position.entry_px)
        day_line = -float(self.params["daily_loss_frac"]) * self.day_start
        week_line = -float(self.params["weekly_loss_frac"]) * self.week_start
        if not self.halted and self.day_pnl + open_pnl <= day_line:
            self.halted = True
            self.halted_days += 1
        if not self.paused and self.week_pnl + open_pnl <= week_line:
            self.paused = True
        return self.halted or self.paused

    def daily_frame(self) -> pd.DataFrame:
        return pd.DataFrame(
            {"session": list(self.daily), "net_pnl": list(self.daily.values())},
            columns=["session", "net_pnl"],
        )

    def sim_result(self) -> SimResult:
        t = self.totals
        n_days = len(self.daily)
        net = t["gross"] - t["fees"] - t["spread"] - t["slippage"]
        return SimResult(
            gross_pnl=t["gross"],
            fees=t["fees"],
            spread_cost=t["spread"],
            slippage_cost=t["slippage"],
            net_pnl=net,
            n_trades=len(self.trades),
            turnover=(t["turn"] / self.equity0 / n_days) if n_days else 0.0,
            max_drawdown=self.max_dd,
            daily_dates=list(self.daily),
            daily_net=list(self.daily.values()),
            halted_days=self.halted_days,
            n_days=n_days,
        )


def _trade_record(
    session: str,
    pos: Position,
    ts: Any,
    px: float,
    reason: str,
    decided: Any,
    gross: float,
    costs: dict[str, float],
) -> dict[str, Any]:
    return {
        "session": session,
        "playbook": pos.playbook,
        "entry_decision_ts": pos.entry_decision_ts,
        "entry_ts": pos.entry_ts,
        "entry_px": pos.entry_px,
        "shares": pos.shares,
        "stop": pos.stop,
        "target": pos.target,
        "risk_per_share": pos.risk_per_share,
        "score": pos.score,
        "items": pos.items,
        "size_mult": pos.size_mult,
        "exit_decision_ts": decided,
        "exit_ts": ts,
        "exit_px": px,
        "reason": reason,
        "gross_pnl": gross,
        **costs,
        "net_pnl": gross - sum(costs.values()),
    }
