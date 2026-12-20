"""VPS-1 v1.1 entry gates (vault note RB-18). Missing inputs fail closed."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from flow_signals.calendar import is_trading_day
from flow_signals.vps1.events import event_skip_reason

V11 = {
    "vix_pct_max": 0.50,
    "vrp_min": 2.0,
    "vix_ratio_max": 1.00,
    "gex_min": 0.0,
    "q": 0.012,
    "delta_band": (-0.18, -0.12),
    "delta_target": -0.15,
    "delta_floor": -0.10,
    "min_credit_frac": 0.12,
    "wall_band": 0.05,
    "net_delta_max_shares": 12.0,
    "vega_min_usd_per_pt": -20.0,
    "gamma_min_shares_per_usd": -2.0,
    "close_short_delta": -0.35,
    "close_atr_buffer": 0.5,
    "close_vix_ratio": 1.05,
    "close_vix_jump": 0.30,
}


@dataclass(frozen=True)
class Market:
    day: date
    spot: float | None
    r: float | None
    q: float
    vix: float | None
    vix_pct: float | None
    vix3m: float | None
    rv20: float | None
    gex: float | None
    low20: float | None
    atr14: float | None
    prior_close: float | None
    put_wall: float | None = None
    call_wall: float | None = None
    flip: float | None = None
    notes: tuple[str, ...] = field(default=())

    @property
    def vix_ratio(self) -> float | None:
        if self.vix is None or self.vix3m is None or self.vix3m <= 0:
            return None
        return self.vix / self.vix3m

    @property
    def vrp(self) -> float | None:
        return None if self.vix is None or self.rv20 is None else self.vix - self.rv20


def third_friday(year: int, month: int) -> date:
    first = date(year, month, 1)
    friday = first + timedelta(days=(4 - first.weekday()) % 7)
    return friday + timedelta(days=14)


def opex_day(year: int, month: int) -> date:
    """Monthly options expiry: the third Friday, or the session before it on a holiday."""

    d = third_friday(year, month)
    while not is_trading_day(d.isoformat()):
        d -= timedelta(days=1)
    return d


def is_opex_thu_fri(day: date) -> bool:
    opex = opex_day(day.year, day.month)
    return day == opex or day == opex - timedelta(days=1)


def gates(m: Market, expiry: date | None) -> list[tuple[str, bool, str]]:
    """(name, passed, detail) for every v1.1 entry gate, in order."""

    out: list[tuple[str, bool, str]] = []

    def check(name: str, value: float | None, ok: bool, detail: str) -> None:
        if value is None:
            out.append((name, False, f"{name}: data unavailable (fail closed)"))
        else:
            out.append((name, ok, detail))

    v = m.vix_pct
    check(
        "vix_pct",
        v,
        v is not None and v <= V11["vix_pct_max"],
        f"VIX pct {v:.2f} (needs <= 0.50)" if v is not None else "",
    )
    vrp = m.vrp
    check(
        "vrp",
        vrp,
        vrp is not None and vrp >= V11["vrp_min"],
        f"VRP {vrp:+.2f} vol pts (needs >= 2)" if vrp is not None else "",
    )
    ratio = m.vix_ratio
    check(
        "vix_ratio",
        ratio,
        ratio is not None and ratio < V11["vix_ratio_max"],
        f"VIX/VIX3M {ratio:.3f} (needs < 1.00)" if ratio is not None else "",
    )
    g = m.gex
    check(
        "gex",
        g,
        g is not None and g >= V11["gex_min"],
        f"prior-day GEX {g:,.0f} (needs >= 0)" if g is not None else "",
    )
    if expiry is None:
        out.append(("events", False, "events: no expiry chosen"))
    else:
        ev = event_skip_reason(m.day, expiry)
        out.append(("events", ev is None, ev or f"no FOMC/CPI through {expiry}"))
    opex = is_opex_thu_fri(m.day)
    out.append(("opex", not opex, "OPEX Thu/Fri: no new entry" if opex else "not OPEX Thu/Fri"))
    return out
