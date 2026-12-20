"""VPS-1 v1.1 strike selection from our own BSM deltas, plus position greek limits.

Short put: 10-14 DTE (closest to 12), own delta in [-0.18, -0.12] nearest -0.15, and strike at or
below min(20-day low, nearest put wall within 5% of spot). If that cap leaves only puts with
delta above -0.10, or the credit is below 12% of width or $0.25, the week is skipped. The long
put is exactly $2 lower. Only unflagged contracts (chain.Contract.usable) are eligible.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from flow_signals.greeks.chain import Contract
from flow_signals.vps1.gates import V11
from flow_signals.vps1.rules import RULES, Put, Spread, pick_expiry, round_cent


@dataclass(frozen=True)
class SpreadGreeks:
    delta_shares: float
    gamma_shares_per_usd: float
    vega_usd_per_pt: float
    theta_usd_per_day: float


def as_put(c: Contract) -> Put:
    return Put(
        c.symbol,
        c.expiry,
        c.strike,
        c.bid,
        c.ask,
        c.delta,
        c.quote_ts.isoformat() if c.quote_ts else "",
    )


def strike_cap(spot: float, low20: float | None, put_wall: float | None) -> float | None:
    if low20 is None:
        return None
    wall_ok = (
        put_wall is not None and put_wall < spot and (spot - put_wall) / spot <= V11["wall_band"]
    )
    return min(low20, put_wall) if wall_ok and put_wall is not None else low20


def spread_greeks(short: Contract, long_: Contract, qty: int = 1) -> SpreadGreeks:
    n = 100.0 * qty
    return SpreadGreeks(
        delta_shares=n * (-(short.delta or 0.0) + (long_.delta or 0.0)),
        gamma_shares_per_usd=n * (-(short.gamma or 0.0) + (long_.gamma or 0.0)),
        vega_usd_per_pt=n * (-(short.vega or 0.0) + (long_.vega or 0.0)) / 100.0,
        theta_usd_per_day=n * (-(short.theta or 0.0) + (long_.theta or 0.0)) / 365.0,
    )


def select(
    contracts: list[Contract], today: date, spot: float, low20: float | None, put_wall: float | None
) -> tuple[Spread | None, str, tuple[Contract, Contract] | None]:
    puts = [c for c in contracts if c.cp == "P"]
    expiry = pick_expiry({c.expiry for c in puts}, today)
    if expiry is None:
        return None, "no SPY expiry 10-14 days out", None
    cap = strike_cap(spot, low20, put_wall)
    if cap is None:
        return None, "20-day low unavailable (fail closed)", None
    chain = [c for c in puts if c.expiry == expiry and c.usable]
    if not chain:
        return None, f"no unflagged puts with own delta for {expiry}", None
    lo, hi = V11["delta_band"]
    under = [c for c in chain if c.strike <= cap]
    band = [c for c in under if lo <= (c.delta or 0.0) <= hi]
    if band:
        short = min(band, key=lambda c: (abs((c.delta or 0.0) - V11["delta_target"]), c.strike))
    elif under:
        short = max(under, key=lambda c: c.strike)
        if (short.delta or 0.0) > V11["delta_floor"]:
            return (
                None,
                f"strike cap {cap:.2f} pushes short delta to {short.delta:.3f} (> -0.10)",
                None,
            )
        if (short.delta or 0.0) < lo:
            return (
                None,
                f"no put in the -0.18..-0.12 delta band at or below the {cap:.2f} cap",
                None,
            )
    else:
        return None, f"no quoted put at or below the {cap:.2f} cap", None
    want = short.strike - RULES["width"]
    long_ = next((c for c in chain if abs(c.strike - want) < 1e-6), None)
    if long_ is None:
        return None, f"no unflagged put at {want:.2f} ($2 below the {short.strike:.2f} short)", None
    credit = short.mid - long_.mid
    first = round_cent(credit)
    floor = max(RULES["min_credit"], V11["min_credit_frac"] * RULES["width"])
    if first < floor:
        cand = Spread(as_put(short), as_put(long_), round(credit, 4), ())
        return cand, f"credit at mid {credit:.3f} < ${floor:.2f}", (short, long_)
    limits = [first]
    second = round(first - RULES["reprice_step"], 2)
    if RULES["max_reprices"] >= 1 and second >= floor:
        limits.append(second)
    return (
        Spread(as_put(short), as_put(long_), round(credit, 4), tuple(limits)),
        "ok",
        (short, long_),
    )


def greek_limit_breaches(new: SpreadGreeks, open_book: list[SpreadGreeks]) -> list[str]:
    total_delta = new.delta_shares + sum(g.delta_shares for g in open_book)
    total_vega = new.vega_usd_per_pt + sum(g.vega_usd_per_pt for g in open_book)
    total_gamma = new.gamma_shares_per_usd + sum(g.gamma_shares_per_usd for g in open_book)
    out = []
    if total_delta > V11["net_delta_max_shares"]:
        out.append(f"net delta {total_delta:+.1f} shares > +12")
    if total_vega < V11["vega_min_usd_per_pt"]:
        out.append(f"vega {total_vega:+.1f} $/pt < -20")
    if total_gamma < V11["gamma_min_shares_per_usd"]:
        out.append(f"gamma {total_gamma:+.2f} shares/$ < -2")
    if new.theta_usd_per_day <= 0:
        out.append(f"theta {new.theta_usd_per_day:+.2f} $/day not > 0")
    return out
