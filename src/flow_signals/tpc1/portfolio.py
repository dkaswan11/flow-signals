"""TPC-1 sizing, slots, correlated groups, daily and drawdown limits, and trade selection."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from flow_signals.tpc1.rules import RULES, group_of
from flow_signals.tpc1.scan import Setup


@dataclass(frozen=True)
class BookState:
    open_symbols: tuple[str, ...]
    equity: float
    peak_equity: float
    last_day_pnl: float

    @property
    def drawdown(self) -> float:
        return 0.0 if self.peak_equity <= 0 else 1.0 - self.equity / self.peak_equity


def shares_for(atr: float, close: float, mult: float = 1.0) -> int:
    """floor(risk$ x mult / (2 x ATR)), capped at 25% notional."""

    if atr <= 0 or close <= 0:
        return 0
    risk = RULES["equity"] * RULES["risk_frac"] * mult
    n = math.floor(risk / (RULES["stop_atr"] * atr))
    cap = math.floor(RULES["equity"] * RULES["notional_cap"] / close)
    return max(0, min(n, cap))


def limits_hit(state: BookState) -> str | None:
    if state.peak_equity - state.equity >= RULES["dd_halt_frac"] * state.peak_equity - 1e-9:
        return "drawdown halt: 10% from peak, review with David"
    if state.last_day_pnl <= -RULES["day_loss_frac"] * RULES["equity"]:
        return "daily loss limit: no new entries this session"
    return None


def select_trades(
    setups: list[Setup],
    state: BookState,
    risk_check: Callable[[Setup, int], list[str]] | None = None,
    book_mult: float = 1.0,
) -> list[Setup]:
    """Mark A setups taken in priority order (score desc, RSI(2) asc); record why others skip."""

    halt = limits_hit(state)
    open_syms = list(state.open_symbols)
    new = 0
    for s in setups:
        if s.grade != "A":
            s.skip_reason = "grade"
    for s in sorted((s for s in setups if s.grade == "A"), key=lambda s: (-s.score, s.rsi2)):
        sym = s.row["symbol"]
        both = s.row.get("gex_neg") == "1" and s.row.get("iv_stress") == "1"
        mult = min(book_mult, RULES["reduced_size"] if both else 1.0)
        n = shares_for(float(s.row["atr14"] or 0.0), float(s.row["close"]), mult)
        grp = group_of(sym)
        if halt:
            s.skip_reason = "daily_limit" if "daily" in halt else "dd_halt"
        elif sym in open_syms:
            s.skip_reason = "already_open"
        elif len(open_syms) >= RULES["max_open"]:
            s.skip_reason = "slots"
        elif new >= RULES["max_new"]:
            s.skip_reason = "slots_new_per_day"
        elif grp and sum(group_of(x) == grp for x in open_syms) >= RULES["max_per_group"]:
            s.skip_reason = "group"
        elif n <= 0:
            s.skip_reason = "size_zero"
        else:
            breaches = risk_check(s, n) if risk_check else []
            if breaches:
                s.skip_reason = "combined_risk: " + "; ".join(breaches)
            else:
                s.taken, s.extra["shares"], s.extra["size_mult"] = 1, n, mult
                open_syms.append(sym)
                new += 1
    return [s for s in setups if s.taken]
