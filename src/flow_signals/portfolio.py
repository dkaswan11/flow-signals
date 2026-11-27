"""Equal-sleeve books. Each sleeve is its own simulation; the book sums dollars."""

from __future__ import annotations

from flow_signals.backtest import SimResult


def book_from_sleeves(sleeves: list[SimResult], starting_equity: float) -> SimResult:
    if not sleeves:
        raise ValueError("book needs at least one sleeve")
    daily: dict[str, float] = {}
    for sleeve in sleeves:
        for day, pnl in zip(sleeve.daily_dates, sleeve.daily_net, strict=True):
            daily[day] = daily.get(day, 0.0) + pnl
    dates = sorted(daily)
    nets = [daily[d] for d in dates]
    cum = 0.0
    peak = starting_equity
    max_dd = 0.0
    for pnl in nets:
        cum += pnl
        equity = starting_equity + cum
        if equity > peak:
            peak = equity
        if peak > 0:
            max_dd = max(max_dd, (peak - equity) / peak)
    n_days = len(dates)
    turnover = sum(s.turnover for s in sleeves) / len(sleeves)
    return SimResult(
        gross_pnl=sum(s.gross_pnl for s in sleeves),
        fees=sum(s.fees for s in sleeves),
        spread_cost=sum(s.spread_cost for s in sleeves),
        slippage_cost=sum(s.slippage_cost for s in sleeves),
        net_pnl=sum(s.net_pnl for s in sleeves),
        n_trades=sum(s.n_trades for s in sleeves),
        turnover=turnover,
        max_drawdown=max_dd,
        daily_dates=dates,
        daily_net=nets,
        halted_days=sum(s.halted_days for s in sleeves),
        n_days=n_days,
    )
