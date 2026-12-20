"""VPS-1 rules as pure functions: VIX gate, expiry/strike selection, order payloads, exits.

Rules (vault note "VPS-1", and BRIEF_2026-12-04_VPS1.md):
- Mondays 10:00 ET, only if the prior VIX close's 252-session percentile is <= 0.50 (the same
  gate as the VRP-fly paper ledger: flow_signals.paper_vrp.prior_vix_pct).
- Sell a SPY put 10-14 calendar days out at about -0.15 delta; buy the put $2 lower. One
  multi-leg limit order at mid; after 5 min, $0.05 less credit once; then skip.
- Net credit >= $0.25 at every price we would send.
- Skip weeks with FOMC or CPI on or before expiry (events.py). At most 2 open spreads.
- The pilot stops at -$150 total paper P&L, or when ledgers/vps1/STOP exists.
- Exits: take profit when the spread costs <= 50% of the credit to close; stop when it costs
  >= 2x the credit; close at 15:30 ET on the trading day before expiry; never hold to
  expiry or assignment.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from flow_signals.calendar import is_half_day, is_trading_day

NY = ZoneInfo("America/New_York")
RULES: dict[str, Any] = {
    "underlying": "SPY",
    "entry_weekday": 0,  # Monday
    "entry_time": time(10, 0),
    "vix_window": 252,
    "vix_pct_max": 0.50,
    "dte_min": 10,
    "dte_max": 14,
    "dte_target": 12,
    "short_delta": -0.15,
    "width": 2.0,
    "min_credit": 0.25,
    "reprice_wait_s": 300,
    "reprice_step": 0.05,
    "max_reprices": 1,
    "qty": 1,
    "max_open": 2,
    "pilot_stop_usd": -150.0,
    "take_profit_frac": 0.50,
    "stop_mult": 2.0,
    "time_exit": time(15, 30),
}
OCC = re.compile(r"^(?P<root>[A-Z]+)(?P<ymd>\d{6})(?P<cp>[CP])(?P<strike>\d{8})$")


@dataclass(frozen=True)
class Put:
    symbol: str
    expiry: date
    strike: float
    bid: float
    ask: float
    delta: float | None
    quote_ts: str = ""

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2.0

    @property
    def valid(self) -> bool:
        return self.bid > 0 and self.ask >= self.bid and self.delta is not None


@dataclass(frozen=True)
class Spread:
    short: Put
    long: Put
    credit_mid: float  # short mid - long mid
    limits: tuple[float, ...]  # the credits we would ask for, in order (mid, then mid - 0.05)

    @property
    def expiry(self) -> date:
        return self.short.expiry


def parse_occ(symbol: str) -> tuple[str, date, str, float] | None:
    m = OCC.match(symbol)
    if not m:
        return None
    ymd = m.group("ymd")
    expiry = date(2000 + int(ymd[:2]), int(ymd[2:4]), int(ymd[4:]))
    return m.group("root"), expiry, m.group("cp"), int(m.group("strike")) / 1000.0


def puts_from_snapshots(snapshots: dict[str, Any]) -> list[Put]:
    """Alpaca /v1beta1/options/snapshots payload -> puts with quotes and delta."""

    out = []
    for symbol, snap in snapshots.items():
        parsed = parse_occ(symbol)
        if parsed is None or parsed[2] != "P":
            continue
        q = snap.get("latestQuote") or {}
        greeks = snap.get("greeks") or {}
        delta = greeks.get("delta")
        out.append(
            Put(
                symbol,
                parsed[1],
                parsed[3],
                float(q.get("bp") or 0.0),
                float(q.get("ap") or 0.0),
                float(delta) if delta is not None else None,
                str(q.get("t") or ""),
            )
        )
    return out


def vix_gate(vix_pct: float) -> tuple[bool, str]:
    if not math.isfinite(vix_pct):
        return False, "VIX percentile unavailable (fail closed)"
    if vix_pct > RULES["vix_pct_max"]:
        return False, f"VIX gate closed: prior-close percentile {vix_pct:.2f} > 0.50"
    return True, f"VIX gate open: prior-close percentile {vix_pct:.2f} <= 0.50"


def pick_expiry(expiries: set[date], today: date) -> date | None:
    """The expiry 10-14 calendar days out closest to 12; ties go to the earlier one."""

    lo, hi, target = RULES["dte_min"], RULES["dte_max"], RULES["dte_target"]
    ok = [e for e in expiries if lo <= (e - today).days <= hi]
    return min(ok, key=lambda e: (abs((e - today).days - target), e)) if ok else None


def round_cent(x: float) -> float:
    return math.floor(x * 100 + 1e-9) / 100.0  # never ask for more credit than mid


def pick_spread(puts: list[Put], today: date) -> tuple[Spread | None, str]:
    """Short put nearest -0.15 delta at the chosen expiry and the put exactly $2 lower."""

    expiry = pick_expiry({p.expiry for p in puts}, today)
    if expiry is None:
        return None, "no SPY expiry 10-14 days out"
    chain = [p for p in puts if p.expiry == expiry and p.valid]
    if not chain:
        return None, f"no quoted puts with delta for {expiry}"
    target = RULES["short_delta"]
    short = min(chain, key=lambda p: (abs((p.delta or 0.0) - target), p.strike))
    want = short.strike - RULES["width"]
    long_ = next((p for p in chain if abs(p.strike - want) < 1e-6), None)
    if long_ is None:
        return None, f"no quoted put at {want:.2f} ($2 below the {short.strike:.2f} short)"
    credit = short.mid - long_.mid
    first = round_cent(credit)
    if first < RULES["min_credit"]:
        # Keep the candidate (no limits) so the skip still records its legs and expiry.
        return Spread(short, long_, round(credit, 4), ()), f"credit at mid {credit:.3f} < $0.25"
    limits = [first]
    second = round(first - RULES["reprice_step"], 2)
    if RULES["max_reprices"] >= 1 and second >= RULES["min_credit"]:
        limits.append(second)
    return Spread(short, long_, round(credit, 4), tuple(limits)), "ok"


def open_order(spread: Spread, credit: float, qty: int = RULES["qty"]) -> dict[str, Any]:
    """Alpaca mleg limit order. A net credit is a NEGATIVE limit_price (Alpaca docs)."""

    return {
        "order_class": "mleg",
        "qty": str(qty),
        "type": "limit",
        "limit_price": f"{-credit:.2f}",
        "time_in_force": "day",
        "legs": [
            {
                "symbol": spread.short.symbol,
                "ratio_qty": "1",
                "side": "sell",
                "position_intent": "sell_to_open",
            },
            {
                "symbol": spread.long.symbol,
                "ratio_qty": "1",
                "side": "buy",
                "position_intent": "buy_to_open",
            },
        ],
    }


def close_order(short_symbol: str, long_symbol: str, debit: float, qty: int) -> dict[str, Any]:
    """Buy the spread back: a net DEBIT is a positive limit_price."""

    return {
        "order_class": "mleg",
        "qty": str(qty),
        "type": "limit",
        "limit_price": f"{debit:.2f}",
        "time_in_force": "day",
        "legs": [
            {
                "symbol": short_symbol,
                "ratio_qty": "1",
                "side": "buy",
                "position_intent": "buy_to_close",
            },
            {
                "symbol": long_symbol,
                "ratio_qty": "1",
                "side": "sell",
                "position_intent": "sell_to_close",
            },
        ],
    }


def last_trading_day_before(expiry: date) -> date:
    d = expiry - timedelta(days=1)
    while not is_trading_day(d.isoformat()):
        d -= timedelta(days=1)
    return d


def exit_reason(credit: float, close_cost: float | None, now: datetime, expiry: date) -> str | None:
    """Why an open spread must be closed now, or None. `close_cost` is the spread's mid, or
    None when it can't be marked: then only the time exit is judged."""

    local = now.astimezone(NY)
    deadline = datetime.combine(last_trading_day_before(expiry), RULES["time_exit"], NY)
    if local >= deadline:
        return "time_exit_1530_day_before_expiry"
    if close_cost is None:
        return None
    if close_cost <= RULES["take_profit_frac"] * credit:
        return "take_profit_50pct"
    if close_cost >= RULES["stop_mult"] * credit:
        return "stop_2x_credit"
    return None


ENTRY_OPEN = time(9, 35)
ENTRY_LAST = time(15, 30)
ENTRY_LAST_HALF_DAY = time(12, 30)


def entry_window(day: date) -> tuple[time, time]:
    """New spreads only from 09:35 to before 15:30 ET (12:30 on a 13:00 early close)."""

    return ENTRY_OPEN, ENTRY_LAST_HALF_DAY if is_half_day(day.isoformat()) else ENTRY_LAST


def entry_blockers(
    now: datetime, open_spreads: int, pilot_pnl: float, stop_file: bool, any_day: bool = False
) -> str | None:
    """Rule-level reasons not to open a spread at all (before looking at the market)."""

    local = now.astimezone(NY)
    if stop_file:
        return "kill switch: ledgers/vps1/STOP exists"
    if pilot_pnl <= RULES["pilot_stop_usd"]:
        return f"pilot stopped: total paper P&L {pilot_pnl:.2f} <= -150"
    if open_spreads >= RULES["max_open"]:
        return f"max open spreads reached ({open_spreads} >= 2)"
    if not any_day and local.weekday() != RULES["entry_weekday"]:
        return f"not an entry day ({local:%A}); entries are Mondays 10:00 ET"
    if not is_trading_day(local.date().isoformat()):
        return "market closed today"
    start, end = entry_window(local.date())
    if not start <= local.time() < end:
        return (
            f"outside the entry window ({start:%H:%M}-{end:%H:%M} ET): {local:%H:%M} ET; "
            "skipped, nothing sent"
        )
    return None


def legs_json(spread: Spread) -> str:
    return json.dumps(
        [
            {
                "symbol": spread.short.symbol,
                "side": "sell",
                "strike": spread.short.strike,
                "bid": spread.short.bid,
                "ask": spread.short.ask,
                "delta": spread.short.delta,
            },
            {
                "symbol": spread.long.symbol,
                "side": "buy",
                "strike": spread.long.strike,
                "bid": spread.long.bid,
                "ask": spread.long.ask,
                "delta": spread.long.delta,
            },
        ],
        separators=(",", ":"),
    )
