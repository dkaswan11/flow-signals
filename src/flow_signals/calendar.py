"""NYSE early closes (13:00 ET), 2016-2026. Checked-in table; extend it each year.

Sources: NYSE holiday and trading-hours notices for each year. Bars after 13:00 on
these days are post-market prints and are dropped before any intraday feature is built.
"""

from __future__ import annotations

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


def is_half_day(session: str) -> bool:
    return session in EARLY_CLOSES


def trim_early_closes(bars: pd.DataFrame) -> pd.DataFrame:
    """Drop bars starting at or after 13:00 ET on early-close sessions."""
    late = bars["session"].isin(EARLY_CLOSES) & (bars["ts"].dt.hour >= 13)
    return bars[~late].reset_index(drop=True)
