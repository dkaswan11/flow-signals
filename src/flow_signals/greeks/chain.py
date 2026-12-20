"""Alpaca indicative option chain -> contracts with our own BSM IV/greeks and quality flags.

The indicative feed is "modified" OPRA with 15-minute-delayed trades, so vendor IV/greeks are a
cross-check only. Flagged contracts (crossed, bid 0, spread/mid > 25%, quote older than 30 min,
or own IV vs vendor IV apart by > 3 vol pts) are used for logging only, never for gates.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any

import pandas as pd

from flow_signals.greeks import bsm
from flow_signals.vps1.rules import NY, parse_occ

MAX_SPREAD_FRAC = 0.25
MAX_QUOTE_AGE = timedelta(minutes=30)
MAX_IV_GAP = 0.03
CLOSE = time(16, 0)


@dataclass(frozen=True)
class Contract:
    symbol: str
    expiry: date
    strike: float
    cp: str
    bid: float
    ask: float
    quote_ts: datetime | None
    vendor_iv: float | None
    vendor_delta: float | None
    iv: float | None = None
    delta: float | None = None
    gamma: float | None = None
    vega: float | None = None
    theta: float | None = None
    flags: tuple[str, ...] = field(default=())

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2.0

    @property
    def usable(self) -> bool:
        return not self.flags and self.delta is not None


def reference_time(now: datetime) -> datetime:
    """Quote age is measured against now during the session, else against the last close."""

    local = now.astimezone(NY)
    close = datetime.combine(local.date(), CLOSE, NY)
    return min(local, close) if local.weekday() < 5 else close - timedelta(days=local.weekday() - 4)


def _ts(raw: Any) -> datetime | None:
    if not raw:
        return None
    try:
        return pd.Timestamp(str(raw)).to_pydatetime()
    except (ValueError, TypeError):
        return None


def build(
    snapshots: dict[str, Any], spot: float, now: datetime, r: float, q: float
) -> list[Contract]:
    ref = reference_time(now)
    out = []
    for symbol, snap in snapshots.items():
        parsed = parse_occ(symbol)
        if parsed is None:
            continue
        _, expiry, cp, strike = parsed
        quote = snap.get("latestQuote") or {}
        bid, ask = float(quote.get("bp") or 0.0), float(quote.get("ap") or 0.0)
        greeks = snap.get("greeks") or {}
        vendor_iv = snap.get("impliedVolatility")
        vendor_delta = greeks.get("delta")
        qts = _ts(quote.get("t"))
        flags = []
        if bid <= 0:
            flags.append("bid0")
        if ask < bid:
            flags.append("crossed")
        mid = (bid + ask) / 2.0
        if bid > 0 and ask >= bid and mid > 0 and (ask - bid) / mid > MAX_SPREAD_FRAC:
            flags.append("wide")
        if qts is None or ref - qts.astimezone(NY) > MAX_QUOTE_AGE:
            flags.append("stale")
        t = bsm.year_fraction(now, expiry)
        iv = bsm.implied_vol(mid, spot, strike, t, r, q, cp) if mid > 0 and not flags else None
        g = bsm.greeks(spot, strike, t, r, q, iv, cp) if iv else None
        if iv is not None and vendor_iv is not None and abs(iv - float(vendor_iv)) > MAX_IV_GAP:
            flags.append("iv_gap")
        if iv is None and "bid0" not in flags and "crossed" not in flags:
            flags.append("no_iv")
        out.append(
            Contract(
                symbol,
                expiry,
                strike,
                cp,
                bid,
                ask,
                qts,
                float(vendor_iv) if vendor_iv is not None else None,
                float(vendor_delta) if vendor_delta is not None else None,
                iv,
                g.delta if g else None,
                g.gamma if g else None,
                g.vega if g else None,
                g.theta if g else None,
                tuple(dict.fromkeys(flags)),
            )
        )
    return out


def gamma_for_gex(c: Contract, spot: float, now: datetime, r: float, q: float) -> float:
    """Own gamma when usable, else BSM gamma from the vendor IV (logging and GEX only)."""

    if c.gamma is not None and c.usable:
        return c.gamma
    if c.vendor_iv and c.vendor_iv > 0:
        t = bsm.year_fraction(now, c.expiry)
        return bsm.greeks(spot, c.strike, t, r, q, c.vendor_iv, c.cp).gamma
    return 0.0


def is_finite(x: float | None) -> bool:
    return x is not None and math.isfinite(x)
