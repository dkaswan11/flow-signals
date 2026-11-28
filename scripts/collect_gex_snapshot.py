"""Archive today's OCC open interest for the GEX Phase C history. No orders, no keys.

Writes data/raw/gex/occ/<fetch date>/<SYMBOL>.txt (raw, local only) and
data/archive/occ/<fetch date>/<SYMBOL>.parquet (parsed, committed so the history lasts). IV for
the same session can be joined later from the DoltHub option_chain table, which keeps
history, so only OI must be captured on the day. Run once per trading day before 09:30 ET.

Flags: --dry-run fetches and parses but writes nothing (works on any day, for setup checks);
--force runs on a non-session and overwrites today's archive. Exit 1 if any symbol failed.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from flow_signals.calendar import is_trading_day
from flow_signals.data.occ import parse_series_search

URL = "https://marketdata.theocc.com/series-search?symbolType=U&symbol={symbol}"
SYMBOLS = ("SPY", "QQQ")
OUT = Path("data/raw/gex/occ")
ARCHIVE = Path("data/archive/occ")
RETRIES = 3
BACKOFF_S = 30
# SPY and QQQ each list ~12k (expiry, strike, right) rows; a few hundred means a broken page.
MIN_ROWS = 1000


def fetch(symbol: str) -> str:
    """The raw series-search text, retried: one miss loses that day's OI for good."""
    req = urllib.request.Request(
        URL.format(symbol=symbol), headers={"User-Agent": "flow-signals-research"}
    )
    for attempt in range(1, RETRIES + 1):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError) as exc:
            print(f"{symbol}: attempt {attempt}/{RETRIES} failed: {exc}", flush=True)
            if attempt == RETRIES:
                raise
            time.sleep(BACKOFF_S * attempt)
    raise AssertionError("unreachable")


def check_frame(frame: pd.DataFrame) -> str | None:
    """None if the parsed OI looks like a real OCC file; otherwise what is wrong."""
    if len(frame) < MIN_ROWS:
        return f"only {len(frame)} rows parsed (expected >= {MIN_ROWS})"
    if float(frame["open_interest"].sum()) <= 0:
        return "total open interest is zero"
    if frame["expiration"].nunique() < 5:
        return f"only {frame['expiration'].nunique()} expiries"
    return None


def archive_one(symbol: str, now: datetime, dry_run: bool, force: bool) -> dict:
    day = now.strftime("%Y-%m-%d")
    keep = ARCHIVE / day / f"{symbol}.parquet"
    if keep.exists() and not force and not dry_run:
        return {"symbol": symbol, "status": "already archived", "archive": str(keep)}
    text = fetch(symbol)
    if not dry_run:
        raw = OUT / day
        raw.mkdir(parents=True, exist_ok=True)
        (raw / f"{symbol}.txt").write_text(text, encoding="utf-8")  # kept even if parse fails
    frame, skipped = parse_series_search(text, symbol)
    problem = check_frame(frame)
    info = {
        "symbol": symbol,
        "rows": len(frame),
        "adjusted_skipped": skipped,
        "total_oi": float(frame["open_interest"].sum()) if len(frame) else 0.0,
        "expiries": int(frame["expiration"].nunique()) if len(frame) else 0,
    }
    if problem:
        return {**info, "status": "FAILED", "error": problem}
    if dry_run:
        return {**info, "status": "dry-run ok (nothing written)"}
    keep.parent.mkdir(parents=True, exist_ok=True)
    frame.assign(fetched_at=now.isoformat()).to_parquet(keep, index=False)
    return {**info, "status": "archived", "archive": str(keep)}


def main(argv: list[str]) -> int:
    now = datetime.now(ZoneInfo("America/New_York"))
    dry_run, force = "--dry-run" in argv, "--force" in argv
    if not is_trading_day(now.strftime("%Y-%m-%d")) and not (force or dry_run):
        print(json.dumps({"skipped": now.strftime("%Y-%m-%d"), "reason": "not an NYSE session"}))
        return 0
    failed = 0
    for symbol in [a for a in argv if not a.startswith("--")] or SYMBOLS:
        try:
            result = archive_one(symbol, now, dry_run, force)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            result = {"symbol": symbol, "status": "FAILED", "error": repr(exc)}
        failed += result["status"] == "FAILED"
        print(json.dumps(result), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
