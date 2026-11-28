"""Daily 25-delta put and call IV from the public DoltHub options database.

Source: https://www.dolthub.com/repositories/post-no-preference/options, table
option_chain, read through DoltHub's anonymous SQL API. No account or key. The
table's primary key starts with `date`, and range scans time out, so this sends
one small query per trading day (taken from the SPY bars on disk) and appends to
a CSV. Re-running skips days already fetched.

Usage: python scripts/fetch_dolt_skew.py data/raw/stocks/SPY-1d.json data/raw/skew.csv
"""

from __future__ import annotations

import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

API = "https://www.dolthub.com/api/v1alpha1/post-no-preference/options/master"
SYMBOLS = ("SPY", "QQQ", "AAPL")
DELTA_LO, DELTA_HI = 0.20, 0.30  # flow_signals.preregister.SKEW_25D
FIRST_DAY = "2019-02-09"  # first date in option_chain
WORKERS = 3
FIELDS = ("act_symbol", "date", "put25", "call25", "n_put", "n_call")


def _sql(day: str) -> str:
    symbols = ",".join(f"'{s}'" for s in SYMBOLS)
    return (
        "SELECT act_symbol, call_put, COUNT(*) AS n, AVG(vol) AS iv FROM option_chain "
        f"WHERE date = '{day}' AND act_symbol IN ({symbols}) "
        f"AND ABS(delta) BETWEEN {DELTA_LO} AND {DELTA_HI} AND vol > 0 "
        "GROUP BY act_symbol, call_put"
    )


def fetch_day(day: str) -> list[dict[str, object]]:
    url = API + "?" + urllib.parse.urlencode({"q": _sql(day)})
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "flow-signals-research"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.loads(resp.read())
            if body.get("query_execution_status") != "Success":
                raise RuntimeError(body.get("query_execution_message", "unknown"))
            return _rows(day, body["rows"])
        except Exception as exc:  # network or API error: back off, then retry
            if attempt == 3:
                print(f"{day} failed: {exc}", flush=True)
                return []
            time.sleep(2.0 * (attempt + 1))
    return []


def _rows(day: str, raw: list[dict[str, str]]) -> list[dict[str, object]]:
    by_symbol: dict[str, dict[str, object]] = {}
    for item in raw:
        row = by_symbol.setdefault(
            item["act_symbol"], {"act_symbol": item["act_symbol"], "date": day}
        )
        side = "put" if item["call_put"].lower().startswith("p") else "call"
        row[f"{side}25"] = float(item["iv"])
        row[f"n_{side}"] = int(item["n"])
    return [r for r in by_symbol.values() if "put25" in r and "call25" in r]


def trading_days(spy_chart: Path) -> list[str]:
    stamps = json.loads(spy_chart.read_text())["chart"]["result"][0]["timestamp"]
    days = {datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%d") for t in stamps}
    return sorted(d for d in days if d >= FIRST_DAY)


def main() -> None:
    spy_chart, out = Path(sys.argv[1]), Path(sys.argv[2])
    done: set[str] = set()
    if out.exists():
        with out.open() as handle:
            done = {row["date"] for row in csv.DictReader(handle)}
    days = [d for d in trading_days(spy_chart) if d not in done]
    print(f"{len(days)} days to fetch, {len(done)} already on disk", flush=True)
    new_file = not out.exists()
    with out.open("a", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            for i, rows in enumerate(pool.map(fetch_day, days)):
                for row in rows:
                    writer.writerow(row)
                handle.flush()
                if i % 100 == 0:
                    print(f"{i}/{len(days)} {days[i]}", flush=True)


if __name__ == "__main__":
    main()
