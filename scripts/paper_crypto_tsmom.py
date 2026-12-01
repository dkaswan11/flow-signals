"""Forward paper ledger for the frozen weekly crypto TSMOM rule (docs/CRYPTO_TSMOM.md).

Paper only: a local CSV, no broker, no orders. Run any day after a Sunday's daily bar is
published on data.binance.vision (Monday morning UTC). It logs one row per decision Sunday:
the 28-day returns, the target weights and the Sunday closes. Rows are never rewritten; a
second run for the same Sunday does nothing. --dry-run prints the row without writing.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import sys
import urllib.request
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from flow_signals.preregister_crypto_tsmom import ASSETS, RULE

LEDGER = Path("data/paper/crypto_tsmom_ledger.csv")
DAILY = "https://data.binance.vision/data/spot/daily/klines/{sym}/1d/{sym}-1d-{day}.zip"
COLUMNS = (
    "decision_sunday",
    "logged_at_utc",
    *(f"{a}_{k}" for a in ASSETS for k in ("close", "ret28", "weight")),
)


def last_sunday(today: date) -> date:
    return today - timedelta(days=(today.weekday() + 1) % 7 or 7)


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "research-client/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return bytes(resp.read())


def close_on(sym: str, day: date) -> float:
    url = DAILY.format(sym=sym, day=day.isoformat())
    blob = get(url)
    want = get(url + ".CHECKSUM").decode().split()[0].lower()
    if hashlib.sha256(blob).hexdigest() != want:
        raise ValueError(f"checksum mismatch {sym} {day}")
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        line = zf.read(zf.namelist()[0]).decode().strip().splitlines()[-1]
    return float(line.split(",")[4])


def decision_row(sunday: date) -> dict[str, str]:
    lb = int(RULE["lookback_days"])
    row = {
        "decision_sunday": sunday.isoformat(),
        "logged_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    for sym in ASSETS:
        now, then = close_on(sym, sunday), close_on(sym, sunday - timedelta(days=lb))
        ret = now / then - 1.0
        row[f"{sym}_close"] = repr(now)
        row[f"{sym}_ret28"] = f"{ret:.6f}"
        row[f"{sym}_weight"] = repr(float(RULE["sleeve_weight"]) if ret > 0 else 0.0)
    return row


def logged(sunday: date) -> bool:
    if not LEDGER.exists():
        return False
    with LEDGER.open(encoding="utf-8") as fh:
        return any(r["decision_sunday"] == sunday.isoformat() for r in csv.DictReader(fh))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--sunday", help="YYYY-MM-DD; default: the most recent Sunday (UTC)")
    args = ap.parse_args(argv)
    sunday = (
        date.fromisoformat(args.sunday) if args.sunday else last_sunday(datetime.now(UTC).date())
    )
    if sunday.weekday() != 6:
        print(f"{sunday} is not a Sunday", flush=True)
        return 2
    if logged(sunday):
        print(f"already logged {sunday}", flush=True)
        return 0
    row = decision_row(sunday)
    if args.dry_run:
        print({"would_log": row}, flush=True)
        return 0
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    new = not LEDGER.exists()
    with LEDGER.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(COLUMNS))
        if new:
            writer.writeheader()
        writer.writerow(row)
    print({"logged": row}, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
