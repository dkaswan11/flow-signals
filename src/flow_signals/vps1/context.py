"""Builds the v1.1 Market and option chain from keyless/market-data sources. Read-only.

Sources: FRED VIXCLS, VXVCLS, DGS3MO; Alpaca SPY daily SIP bars (data host); SqueezeMetrics
DIX.csv; the Alpaca indicative chain (data host) and contract open interest (paper host GET).
Every value is the last one dated strictly before today. A source outage leaves that value None,
so the gate fails closed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

from flow_signals.calendar import require_trading_days
from flow_signals.greeks import chain, gex, sqz, vol
from flow_signals.greeks.bsm import year_fraction
from flow_signals.greeks.vol import GetText, http_text
from flow_signals.paper_vrp import prior_vix_pct
from flow_signals.vps1.broker import PaperBroker
from flow_signals.vps1.gates import V11, Market
from flow_signals.vps1.rules import NY, RULES

CHAIN_DAYS = 45
SIP_DELAY = timedelta(minutes=16)


@dataclass(frozen=True)
class Context:
    market: Market
    contracts: list[chain.Contract]


def wilder_atr(h: np.ndarray, lo: np.ndarray, c: np.ndarray, n: int = 14) -> float | None:
    if len(c) < n + 1:
        return None
    prev = np.concatenate(([c[0]], c[:-1]))
    tr = np.maximum(h - lo, np.maximum(np.abs(h - prev), np.abs(lo - prev)))[1:]
    atr = float(tr[:n].mean())
    for x in tr[n:]:
        atr = (atr * (n - 1) + float(x)) / n
    return atr


def spy_daily(broker: PaperBroker, now: datetime) -> pd.DataFrame:
    local = now.astimezone(NY)
    start = (local - timedelta(days=120)).date().isoformat()
    end = (now - SIP_DELAY).astimezone(NY).isoformat()
    rows = broker.daily_bars([RULES["underlying"]], start, end).get(RULES["underlying"], [])
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    frame["date"] = pd.to_datetime(frame["t"], utc=True).dt.tz_convert(NY).dt.strftime("%Y-%m-%d")
    require_trading_days(frame["date"], "vps1 SPY daily bars")
    frame = frame.rename(columns={"o": "open", "h": "high", "l": "low", "c": "close"})
    return frame[frame["date"] < local.date().isoformat()].reset_index(drop=True)


def build(
    now: datetime, broker: PaperBroker, get: GetText = http_text, with_chain: bool = True
) -> Context:
    local = now.astimezone(NY)
    today = local.date()
    day = today.isoformat()
    notes = []
    vix_s, vix3m_s, r_s = vol.fred("VIXCLS", get), vol.fred("VXVCLS", get), vol.fred("DGS3MO", get)
    for name, s in (("VIXCLS", vix_s), ("VXVCLS", vix3m_s), ("DGS3MO", r_s)):
        if s is None:
            notes.append(f"FRED {name} unavailable")
    vix = vol.last_before(vix_s, day)
    pct = prior_vix_pct(vix_s, day) if vix_s is not None else float("nan")
    r_pct = vol.last_before(r_s, day)
    bars = spy_daily(broker, now)
    rv20 = low20 = atr14 = prior_close = None
    if len(bars) >= 21:
        rv20 = vol.realized_vol(bars["close"].astype(float), 20)
        low20 = float(bars["low"].astype(float).iloc[-20:].min())
        atr14 = wilder_atr(*(bars[k].to_numpy(float) for k in ("high", "low", "close")))
        prior_close = float(bars["close"].iloc[-1])
    else:
        notes.append("SPY daily bars unavailable")
    g = sqz.prior_gex(sqz.gex_series(get), day)
    if g is None:
        notes.append("SqueezeMetrics GEX unavailable")
    spot = broker.latest_price(RULES["underlying"])
    r = r_pct / 100.0 if r_pct is not None else None
    q = float(V11["q"])
    contracts: list[chain.Contract] = []
    put_wall = call_wall = flip = None
    if r is not None and with_chain:
        lo, hi = spot * 0.90, spot * 1.10
        snaps = broker.put_snapshots(
            RULES["underlying"],
            (today + timedelta(days=RULES["dte_min"])).isoformat(),
            (today + timedelta(days=RULES["dte_max"])).isoformat(),
        )
        contracts = chain.build(snaps, spot, now, r, q)
        wall_snaps = broker.chain_snapshots(
            RULES["underlying"], day, (today + timedelta(days=CHAIN_DAYS)).isoformat(), lo, hi
        )
        legs = _gex_legs(broker, wall_snaps, spot, now, r, q, today)
        if legs:
            prof = gex.profile(legs, spot, r, q)
            put_wall, call_wall, flip = prof.put_wall, prof.call_wall, prof.flip
        else:
            notes.append("open interest unavailable: no put wall")
    elif r is None:
        notes.append("risk-free rate unavailable: own greeks not computed")
    market = Market(
        day=today,
        spot=spot,
        r=r,
        q=q,
        vix=vix,
        vix_pct=pct if np.isfinite(pct) else None,
        vix3m=vol.last_before(vix3m_s, day),
        rv20=rv20,
        gex=g,
        low20=low20,
        atr14=atr14,
        prior_close=prior_close,
        put_wall=put_wall,
        call_wall=call_wall,
        flip=flip,
        notes=tuple(notes),
    )
    return Context(market, contracts)


def _gex_legs(
    broker: PaperBroker,
    snaps: dict[str, Any],
    spot: float,
    now: datetime,
    r: float,
    q: float,
    today: date,
) -> list[gex.Leg]:
    oi = {
        c["symbol"]: float(c.get("open_interest") or 0.0)
        for c in broker.option_contracts(
            RULES["underlying"], today.isoformat(), (today + timedelta(days=CHAIN_DAYS)).isoformat()
        )
    }
    legs = []
    for c in chain.build(snaps, spot, now, r, q):
        n = oi.get(c.symbol, 0.0)
        iv = c.iv if c.usable else c.vendor_iv
        if n > 0 and iv:
            legs.append(gex.Leg(c.strike, c.cp, n, iv, year_fraction(now, c.expiry)))
    return legs
