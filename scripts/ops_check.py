"""Health report for the scheduled OCC archive and the VRP, crypto and ADD paper ledgers. Read-only.

Usage (from the ops checkout, see docs/OPS.md):  python scripts/ops_check.py
Exit 0 = healthy, 1 = something needs a look (each problem is printed).
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from flow_signals.ops_health import (
    archive_gaps,
    calendar_problems,
    ledger_problems,
    status_problems,
)
from flow_signals.preregister import VRP_PAPER

ARCHIVE = Path("data/archive/occ")
FIRST_ARCHIVE_DAY = "2026-11-27"  # the archive started on this session


def _status(name: str) -> dict | None:
    path = Path("logs") / f"{name}.status.json"
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else None


def main() -> int:
    now = datetime.now(ZoneInfo("America/New_York"))
    ledger = pd.read_csv(VRP_PAPER["ledger"], dtype={"entry": str, "expiry": str})
    problems = (
        status_problems(_status("occ_archive"), "occ_archive", now)
        + status_problems(_status("paper_vrp"), "paper_vrp", now)
        + status_problems(_status("paper_crypto"), "paper_crypto", now, max_age_days=9)
        + status_problems(_status("paper_add"), "paper_add", now, max_age_days=3)
        + archive_gaps(ARCHIVE, FIRST_ARCHIVE_DAY, now)
        + ledger_problems(ledger, now)
        + calendar_problems(now)
    )
    days = sorted(p.name for p in ARCHIVE.iterdir() if p.is_dir()) if ARCHIVE.exists() else []
    print(
        json.dumps(
            {
                "checked_at": now.isoformat(timespec="seconds"),
                "archive_days": len(days),
                "latest_archive": days[-1] if days else None,
                "ledger_rows": len(ledger),
                "ledger_settled": int(ledger["settle"].notna().sum()),
                "problems": problems,
            },
            indent=1,
        )
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
