"""Health checks for the two scheduled local tasks (OCC archive, VRP paper ledger).

Pure functions so they can be tested offline; scripts/ops_check.py wires them to disk.
Each returns a list of human-readable problems (empty = healthy).
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from flow_signals.calendar import HOLIDAYS_COVER_THROUGH, is_trading_day
from flow_signals.paper_vrp import COLUMNS

ARCHIVE_SYMBOLS = ("SPY", "QQQ")
OCC_RUN_MINUTES = 8 * 60 + 30
VRP_RUN_MINUTES = 16 * 60 + 20


def expected_archive_days(first: str, now: datetime) -> list[str]:
    """NYSE sessions from `first` through today (today only once its 08:30 run is due)."""
    today = now.strftime("%Y-%m-%d")
    days = pd.date_range(first, today, freq="D").strftime("%Y-%m-%d")
    due_today = now.hour * 60 + now.minute >= OCC_RUN_MINUTES + 15
    return [d for d in days if is_trading_day(d) and (d < today or due_today)]


def archive_gaps(root: Path, first: str, now: datetime) -> list[str]:
    missing = []
    for day in expected_archive_days(first, now):
        for symbol in ARCHIVE_SYMBOLS:
            if not (root / day / f"{symbol}.parquet").exists():
                missing.append(f"OCC archive missing {day}/{symbol}")
    return missing


def status_problems(
    status: dict[str, Any] | None, name: str, now: datetime, max_age_days: int = 4
) -> list[str]:
    """Last run must have exited 0 and be recent enough (4 days covers a long weekend;
    weekly tasks pass a longer limit)."""
    if status is None:
        return [f"{name}: no status file yet (task has not run from this checkout)"]
    problems = []
    if int(status.get("exit", 1)) != 0:
        problems.append(f"{name}: last run exited {status.get('exit')} ({status.get('note')})")
    finished = pd.Timestamp(status.get("finished"))
    if (pd.Timestamp(now.replace(tzinfo=None)) - finished) > pd.Timedelta(days=max_age_days):
        problems.append(f"{name}: last run finished {finished}, more than {max_age_days} days ago")
    return problems


def ledger_problems(ledger: pd.DataFrame, now: datetime) -> list[str]:
    problems = []
    if tuple(ledger.columns) != COLUMNS:
        problems.append(f"ledger columns {list(ledger.columns)} != {list(COLUMNS)}")
        return problems
    if ledger["entry"].duplicated().any():
        problems.append("ledger has duplicate entry dates")
    stale = pd.Timestamp(now.strftime("%Y-%m-%d")) - pd.Timedelta(days=4)
    open_rows = ledger[ledger["settle"].isna()]
    late = open_rows[pd.to_datetime(open_rows["expiry"]) < stale]
    problems += [
        f"ledger row {r.entry} expired {r.expiry} but is unsettled" for r in late.itertuples()
    ]
    return problems


def calendar_problems(now: datetime, warn_days: int = 60) -> list[str]:
    left = (pd.Timestamp(HOLIDAYS_COVER_THROUGH) - pd.Timestamp(now.strftime("%Y-%m-%d"))).days
    if left < warn_days:
        return [f"calendar.HOLIDAYS covers only through {HOLIDAYS_COVER_THROUGH}: extend it"]
    return []
