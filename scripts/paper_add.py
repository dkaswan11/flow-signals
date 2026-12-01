"""Forward paper ledger for Axum ADD v4.0 (flow_signals.paper_add, docs/ADR.md).

Paper only: a local CSV, no broker, no orders, no keys, no account. Run once a day after
Binance publishes the previous UTC day's 1-minute file on data.binance.vision (a few hours
after 00:00 UTC; any time after 08:00 ET is safe). It logs every finished UTC day since the
last run (up to 10 days back), with the zips checked against Binance's SHA-256. Rows are
never rewritten; a second run does nothing. --dry-run prints the rows without writing.

    python scripts/paper_add.py [--dry-run]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.request
from datetime import UTC, date, datetime
from functools import cache

import pandas as pd

from flow_signals.paper_add import LEDGER, load_ledger, parse_kline_zip, run_once, save_ledger
from flow_signals.paper_add import summary as ledger_summary

DAILY = "https://data.binance.vision/data/futures/um/daily/klines/{sym}/1m/{sym}-1m-{day}.zip"
HEADERS = {"User-Agent": "research-client/1.0"}
RETRIES = 3


def get(url: str) -> bytes:
    for attempt in range(1, RETRIES + 1):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=60) as resp:
                return bytes(resp.read())
        except OSError as exc:
            status = getattr(exc, "code", None)
            if status == 404 or attempt == RETRIES:  # not published yet: no point retrying
                raise
            print(f"{url}: attempt {attempt}/{RETRIES} failed: {exc}", flush=True)
            time.sleep(10 * attempt)
    raise AssertionError("unreachable")


@cache
def fetch(sym: str, day: date) -> pd.DataFrame:
    url = DAILY.format(sym=sym, day=day.isoformat())
    blob = get(url)
    want = get(url + ".CHECKSUM").decode().split()[0].lower()
    if hashlib.sha256(blob).hexdigest() != want:
        raise ValueError(f"checksum mismatch {sym} {day}")
    frame = parse_kline_zip(blob)
    if frame.empty:
        raise ValueError(f"empty file {sym} {day}")
    return frame


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    ledger = load_ledger(LEDGER)
    before = len(ledger)
    ledger, notes = run_once(datetime.now(UTC), ledger, fetch)
    for note in notes:
        print(note, flush=True)
    if args.dry_run:
        print(ledger.iloc[before:].to_string(index=False), flush=True)
        return 0
    if len(ledger) > before:
        save_ledger(ledger, LEDGER)
    print(json.dumps({"rows": len(ledger), **ledger_summary(ledger)}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
