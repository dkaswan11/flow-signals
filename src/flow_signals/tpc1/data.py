"""TPC-1 market data, read-only: Alpaca daily SIP bars, FRED VIX/VIX3M/DGS3MO, SqueezeMetrics
GEX and the Alpaca indicative option chain. Every function degrades to None/empty on an outage.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

from flow_signals.calendar import is_trading_day, require_trading_days
from flow_signals.greeks import chain, gex, sqz, vol
from flow_signals.greeks.bsm import year_fraction
from flow_signals.greeks.vol import GetText, http_text
from flow_signals.tpc1.greektags import SKEW_DTE, ChainData
from flow_signals.tpc1.rules import RULES
from flow_signals.tpc1.scan import Regime
from flow_signals.vps1.broker import PaperBroker
from flow_signals.vps1.gates import V11
from flow_signals.vps1.rules import NY

SIP_DELAY = timedelta(minutes=16)
SESSION_DONE = (16, 20)
GEX_DAYS = 45
CHAIN_STRIKES = (0.78, 1.10)
GEX_BAND = 0.10


def scan_day(now: datetime) -> date:
    """The last session whose daily bar is final: today after 16:20 ET, else the prior one."""

    local = now.astimezone(NY)
    d = local.date()
    if not (is_trading_day(d.isoformat()) and (local.hour, local.minute) >= SESSION_DONE):
        d -= timedelta(days=1)
        while not is_trading_day(d.isoformat()):
            d -= timedelta(days=1)
    return d


def bars_frame(rows: list[dict[str, Any]], through: date) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    frame["date"] = pd.to_datetime(frame["t"], utc=True).dt.tz_convert(NY).dt.strftime("%Y-%m-%d")
    require_trading_days(frame["date"], "tpc1 daily bars")
    frame = frame.rename(
        columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"}
    )
    frame = frame[frame["date"] <= through.isoformat()]
    cols = ["date", "open", "high", "low", "close", "volume"]
    return frame[cols].drop_duplicates("date").sort_values("date").reset_index(drop=True)


def load_bars(
    broker: PaperBroker, now: datetime, symbols: tuple[str, ...], through: date
) -> dict[str, pd.DataFrame]:
    start = (through - timedelta(days=RULES["bars_lookback_days"])).isoformat()
    end = (now - SIP_DELAY).astimezone(NY).isoformat()
    raw = broker.daily_bars(list(symbols), start, end)
    return {s: bars_frame(raw.get(s, []), through) for s in symbols if raw.get(s)}


def _through(s: pd.Series | None, day: date) -> pd.Series | None:
    return None if s is None else s[s.index <= day.isoformat()]


def regime(
    day: date, spy: pd.DataFrame | None, get: GetText = http_text
) -> tuple[Regime, list[str]]:
    """Values known by the close of `day` (FRED rows dated <= day; GEX from the prior day)."""

    notes = []
    vix_s = _through(vol.fred("VIXCLS", get), day)
    vix3m_s = _through(vol.fred("VXVCLS", get), day)
    vix = vix_med = vix_pct = vix3m = None
    if vix_s is not None and len(vix_s):
        vix = float(vix_s.iloc[-1])
        hist = vix_s.iloc[-RULES["vix_window"] :]
        vix_med = float(hist.median())
        vix_pct = vol.percentile_rank(vix_s.iloc[:-1], vix, RULES["vix_window"])
    else:
        notes.append("FRED VIXCLS unavailable")
    if vix3m_s is not None and len(vix3m_s):
        vix3m = float(vix3m_s.iloc[-1])
    else:
        notes.append("FRED VXVCLS unavailable")
    rv20 = None
    if spy is not None and len(spy) > 21:
        rv20 = vol.realized_vol(spy["close"].astype(float), 20)
    else:
        notes.append("SPY bars unavailable: no RV20/VRP")
    g = sqz.prior_gex(sqz.gex_series(get), day.isoformat())
    if g is None:
        notes.append("SqueezeMetrics GEX unavailable")
    return Regime(vix, vix_med, vix_pct, vix3m, rv20, g), notes


def risk_free(day: date, get: GetText = http_text) -> float | None:
    s = _through(vol.fred("DGS3MO", get), day)
    return float(s.iloc[-1]) / 100.0 if s is not None and len(s) else None


def fetch_chain(
    broker: PaperBroker,
    symbol: str,
    now: datetime,
    spot: float,
    r: float,
    with_gex: bool,
) -> ChainData | None:
    """10-60 DTE chain (K/S 0.78-1.10) with own greeks; plus the dealer-gamma profile if asked."""

    today = now.astimezone(NY).date()
    q = float(V11["q"])
    try:
        snaps = broker.chain_snapshots(
            symbol,
            (today + timedelta(days=SKEW_DTE[0])).isoformat(),
            (today + timedelta(days=SKEW_DTE[1])).isoformat(),
            spot * CHAIN_STRIKES[0],
            spot * CHAIN_STRIKES[1],
        )
    except (OSError, ValueError, KeyError):
        return None
    contracts = chain.build(snaps, spot, now, r, q)
    prof = None
    notes: list[str] = []
    if with_gex:
        try:
            prof = gamma_profile(broker, symbol, now, spot, r, q)
        except (OSError, ValueError, KeyError) as exc:
            notes.append(f"gex unavailable: {type(exc).__name__}")
    return ChainData(spot, contracts, snaps, prof, tuple(notes))


def gamma_profile(
    broker: PaperBroker, symbol: str, now: datetime, spot: float, r: float, q: float
) -> gex.Profile | None:
    today = now.astimezone(NY).date()
    end = (today + timedelta(days=GEX_DAYS)).isoformat()
    lo, hi = spot * (1 - GEX_BAND), spot * (1 + GEX_BAND)
    snaps = broker.chain_snapshots(symbol, today.isoformat(), end, lo, hi)
    oi = {
        c["symbol"]: float(c.get("open_interest") or 0.0)
        for c in broker.option_contracts(symbol, today.isoformat(), end)
    }
    legs = []
    for c in chain.build(snaps, spot, now, r, q):
        n = oi.get(c.symbol, 0.0)
        iv = c.iv if c.usable else c.vendor_iv
        if n > 0 and iv:
            legs.append(gex.Leg(c.strike, c.cp, n, iv, year_fraction(now, c.expiry)))
    return gex.profile(legs, spot, r, q) if legs else None
