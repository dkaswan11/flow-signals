"""NYSE early closes (13:00 ET), 2016-2026. Checked-in table; extend it each year.

Sources: NYSE holiday and trading-hours notices for each year. Bars after 13:00 on
these days are post-market prints and are dropped before any intraday feature is built.
"""

from __future__ import annotations

from collections.abc import Iterable

import pandas as pd

EARLY_CLOSES = frozenset(
    {
        "2016-11-25",
        "2017-07-03",
        "2017-11-24",
        "2018-07-03",
        "2018-11-23",
        "2018-12-24",
        "2019-07-03",
        "2019-11-29",
        "2019-12-24",
        "2020-11-27",
        "2020-12-24",
        "2021-11-26",
        "2022-11-25",
        "2023-07-03",
        "2023-11-24",
        "2024-07-03",
        "2024-11-29",
        "2024-12-24",
        "2025-07-03",
        "2025-11-28",
        "2025-12-24",
        "2026-11-27",
        "2026-12-24",
    }
)


# Full-day NYSE closures, used by the daily OI collector to skip non-sessions. Extend yearly.
HOLIDAYS = frozenset(
    {
        "2026-12-25",
        "2026-11-26",
        "2027-01-01",
        "2027-01-18",
        "2027-02-15",
        "2027-03-26",
        "2027-05-31",
        "2027-06-18",
        "2027-07-05",
        "2027-09-06",
        "2027-11-25",
        "2027-12-24",
    }
)


def is_half_day(session: str) -> bool:
    return session in EARLY_CLOSES


def is_trading_day(session: str) -> bool:
    """True for NYSE sessions (weekdays not in HOLIDAYS). Covers 2026-11 through 2027."""
    return pd.Timestamp(session).day_of_week < 5 and session not in HOLIDAYS


def require_trading_days(days: Iterable[str], source: str) -> None:
    """Fail closed when a daily bar is dated on a weekend or holiday, e.g. a bar labelled with the
    prior evening (21:00 ET Sunday) by a 23-hour session feed."""

    bad = sorted({d for d in days if not is_trading_day(d)})
    if bad:
        raise ValueError(f"{source}: daily bars dated on non-trading days {bad[:5]}; refusing them")


def trim_early_closes(bars: pd.DataFrame) -> pd.DataFrame:
    """Drop bars starting at or after 13:00 ET on early-close sessions."""
    late = bars["session"].isin(EARLY_CLOSES) & (bars["ts"].dt.hour >= 13)
    return bars[~late].reset_index(drop=True)
