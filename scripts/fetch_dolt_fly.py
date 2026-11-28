"""SPY option quotes for the VRP butterfly study (docs/VRP.md), from DoltHub's free API.

Source: DoltHub post-no-preference/options, table option_chain, anonymous SQL. No account
or key. One query per weekly entry date: expiries 7-45 days out, strikes within 10% of
spot. Entry dates are the first SPY chain date of each ISO week (taken from the skew panel,
which records every date the table has SPY rows). Appends to a CSV; re-runs skip done days.

Usage: python scripts/fetch_dolt_fly.py data/raw/vrp/spy_chains.csv
"""

from __future__ import annotations

import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from flow_signals.preregister import VRP_FLY
from flow_signals.studies.vrp import entry_dates

API = "https://www.dolthub.com/api/v1alpha1/post-no-preference/options/master"
FIELDS = ("date", "expiration", "strike", "call_put", "bid", "ask", "vol", "delta")
WORKERS = 3


def _sql(day: str, spot: float) -> str:
    lo, hi = spot * (1 - VRP_FLY["strike_band_pct"]), spot * (1 + VRP_FLY["strike_band_pct"])
    first = (pd.Timestamp(day) + pd.Timedelta(days=VRP_FLY["min_dte"])).strftime("%Y-%m-%d")
    last = (pd.Timestamp(day) + pd.Timedelta(days=VRP_FLY["max_dte"])).strftime("%Y-%m-%d")
    return (
        "SELECT date, expiration, strike, call_put, bid, ask, vol, delta FROM option_chain "
        f"WHERE date = '{day}' AND act_symbol = 'SPY' "
        f"AND expiration BETWEEN '{first}' AND '{last}' "
        f"AND strike BETWEEN {lo:.2f} AND {hi:.2f}"
    )


def fetch_day(day: str, spot: float) -> list[dict[str, str]]:
    url = API + "?" + urllib.parse.urlencode({"q": _sql(day, spot)})
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "flow-signals-research"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read())
            if body.get("query_execution_status") != "Success":
                raise RuntimeError(body.get("query_execution_message", "unknown"))
            return [{k: r[k] for k in FIELDS} for r in body["rows"]]
        except Exception as exc:  # network or API error: back off, then retry
            if attempt == 3:
                print(f"{day} failed: {exc}", flush=True)
                return []
            time.sleep(2.0 * (attempt + 1))
    return []


def main() -> None:
    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    done: set[str] = set()
    if out.exists():
        with out.open() as handle:
            done = {row["date"] for row in csv.DictReader(handle)}
    todo = [(d, s) for d, s in entry_dates(Path("data/processed")) if d not in done]
    print(f"{len(todo)} entry dates to fetch, {len(done)} on disk", flush=True)
    new_file = not out.exists()
    with out.open("a", newline="") as handle, ThreadPoolExecutor(WORKERS) as pool:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        for i, rows in enumerate(pool.map(lambda a: fetch_day(*a), todo), 1):
            writer.writerows(rows)
            if i % 25 == 0:
                handle.flush()
                print(f"{i}/{len(todo)}", flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
