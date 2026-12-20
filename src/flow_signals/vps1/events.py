"""FOMC and CPI dates for the VPS-1 event skip. Official sources, read 2026-12-04:

- FOMC: https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm (last update 2026-11-18).
  Both meeting days are listed. The 2027 dates are "tentative until confirmed at the meeting
  immediately preceding it". The page also lists 2028-01-25/26.
- CPI: BLS release schedules for 2026 and 2027 (https://www.bls.gov/schedule/news_release/cpi.htm),
  08:30 ET release days.

A window that runs past COVERED_THROUGH fails closed: the week is skipped as "event calendar
not covered" until this table is extended.
"""

from __future__ import annotations

from datetime import date

FOMC_DAYS = tuple(
    date.fromisoformat(d)
    for d in (
        "2026-01-27",
        "2026-01-28",
        "2026-03-17",
        "2026-03-18",
        "2026-04-28",
        "2026-04-29",
        "2026-06-16",
        "2026-06-17",
        "2026-07-28",
        "2026-07-29",
        "2026-09-15",
        "2026-09-16",
        "2026-10-27",
        "2026-10-28",
        "2026-12-08",
        "2026-12-09",
        "2027-01-26",
        "2027-01-27",
        "2027-03-16",
        "2027-03-17",
        "2027-04-27",
        "2027-04-28",
        "2027-06-08",
        "2027-06-09",
        "2027-07-27",
        "2027-07-28",
        "2027-09-14",
        "2027-09-15",
        "2027-10-26",
        "2027-10-27",
        "2027-11-16",
        "2027-11-17",
        "2028-01-25",
        "2028-01-26",
    )
)
CPI_DAYS = tuple(
    date.fromisoformat(d)
    for d in (
        "2026-01-13",
        "2026-02-13",
        "2026-03-11",
        "2026-04-10",
        "2026-05-12",
        "2026-06-10",
        "2026-07-14",
        "2026-08-12",
        "2026-09-11",
        "2026-10-14",
        "2026-11-10",
        "2026-12-10",
        "2027-01-13",
        "2027-02-11",
        "2027-03-10",
        "2027-04-13",
        "2027-05-12",
        "2027-06-10",
        "2027-07-14",
        "2027-08-11",
        "2027-09-14",
        "2027-10-14",
        "2027-11-10",
        "2027-12-10",
    )
)
# The latest date for which both calendars are known (BLS 2027 runs through 2027-12-10).
COVERED_THROUGH = date(2027, 12, 10)


def events_between(start: date, end: date) -> list[tuple[date, str]]:
    """FOMC meeting days and CPI release days in [start, end], sorted."""

    out = [(d, "FOMC") for d in FOMC_DAYS if start <= d <= end]
    out += [(d, "CPI") for d in CPI_DAYS if start <= d <= end]
    return sorted(out)


def event_skip_reason(entry: date, expiry: date) -> str | None:
    """Why a spread entered on `entry` and expiring on `expiry` must be skipped, or None."""

    if expiry > COVERED_THROUGH:
        return f"event calendar covers only through {COVERED_THROUGH}: skip (fail closed)"
    hits = events_between(entry, expiry)
    if hits:
        names = ", ".join(f"{name} {d}" for d, name in hits)
        return f"event before expiry ({names})"
    return None
