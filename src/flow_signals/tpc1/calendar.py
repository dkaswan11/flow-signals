"""FOMC, CPI and NFP dates for TPC-1's C5 (no release on t+1 or t+2).

FOMC and CPI come from vps1/events.py. NFP (BLS Employment Situation, 08:30 ET) comes from the
BLS 2026 and 2027 schedules, read 2026-12-04; none is marked tentative.
"""

from __future__ import annotations

import hashlib
from datetime import date, timedelta

import pandas as pd

from flow_signals.calendar import is_trading_day
from flow_signals.vps1.events import CPI_DAYS, FOMC_DAYS

NFP_DAYS = tuple(
    date.fromisoformat(d)
    for d in (
        "2026-01-09",
        "2026-02-11",
        "2026-03-06",
        "2026-04-03",
        "2026-05-08",
        "2026-06-05",
        "2026-07-02",
        "2026-08-07",
        "2026-09-04",
        "2026-10-02",
        "2026-11-06",
        "2026-12-04",
        "2027-01-08",
        "2027-02-05",
        "2027-03-05",
        "2027-04-02",
        "2027-05-07",
        "2027-06-04",
        "2027-07-02",
        "2027-08-06",
        "2027-09-03",
        "2027-10-08",
        "2027-11-05",
        "2027-12-03",
    )
)
COVERED_THROUGH = date(2027, 12, 3)
EVENTS = {"FOMC": FOMC_DAYS, "CPI": CPI_DAYS, "NFP": NFP_DAYS}


def next_sessions(day: date, n: int) -> list[date]:
    out, d = [], day
    while len(out) < n:
        d += timedelta(days=1)
        if is_trading_day(d.isoformat()):
            out.append(d)
    return out


def events_on(days: list[date]) -> list[str]:
    return [f"{name} {d}" for d in days for name, dates in EVENTS.items() if d in dates]


def calendar_clear(day: date) -> bool | None:
    """C5: no FOMC/CPI/NFP on the next two sessions. None past the covered range (tag NA)."""

    nxt = next_sessions(day, 2)
    if nxt[-1] > COVERED_THROUGH:
        return None
    return not events_on(nxt)


def calendar_hash() -> str:
    payload = repr(sorted((k, tuple(map(str, v))) for k, v in EVENTS.items()))
    return hashlib.sha256(payload.encode()).hexdigest()


def ny_date(ts: str) -> str:
    """America/New_York calendar date of a timestamp with a zone (e.g. Alpaca's filled_at
    "2026-12-09T01:30:00Z" is Dec 8 in New York). A timestamp without a zone is refused."""

    t = pd.Timestamp(ts)
    if t.tzinfo is None:
        raise ValueError(f"timestamp without a time zone: {ts!r}")
    return t.tz_convert("America/New_York").strftime("%Y-%m-%d")
