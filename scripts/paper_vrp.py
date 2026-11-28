"""Forward paper ledger for vrp_fly_vix. Local file only: no broker, no orders, no keys.

Run after 16:15 ET. On the first NYSE session of an ISO week it logs that week's fly
(whether or not the VIX gate is on, so the ungated comparison stays available). Every
run settles rows whose expiry has passed. Quotes: Yahoo options and chart (research-only,
free, no account). Ledger: data/paper/vrp_ledger.csv (committed as the forward record).

Usage: python scripts/paper_vrp.py   (the schedule logic is in flow_signals.paper_vrp.run_once)
       python scripts/paper_vrp.py --dry-run   (setup check: fetch + build, write nothing)
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar
from zoneinfo import ZoneInfo

import pandas as pd

from flow_signals.data.yahoo import bars_from_chart
from flow_signals.paper_vrp import COLUMNS, chain_rows, entry_row, run_once, verdict
from flow_signals.preregister import VRP_PAPER

UA = {"User-Agent": "Mozilla/5.0"}
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range={rng}&interval=1d"
OPTIONS = "https://query2.finance.yahoo.com/v7/finance/options/SPY?crumb={crumb}"
T = TypeVar("T")


def _opener() -> tuple[urllib.request.OpenerDirector, str]:
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
    try:
        opener.open(urllib.request.Request("https://fc.yahoo.com", headers=UA), timeout=20)
    except urllib.error.HTTPError:
        pass
    crumb_req = urllib.request.Request(
        "https://query1.finance.yahoo.com/v1/test/getcrumb", headers=UA
    )
    return opener, opener.open(crumb_req, timeout=20).read().decode()


def _get(opener: urllib.request.OpenerDirector, url: str) -> dict:
    return json.loads(opener.open(urllib.request.Request(url, headers=UA), timeout=40).read())


def closes(opener: urllib.request.OpenerDirector, sym: str, rng: str) -> pd.Series:
    bars = bars_from_chart(_get(opener, CHART.format(sym=sym, rng=rng)), sym)
    return bars.set_index("date")["close"].astype(float).sort_index()


def spy_chain(opener: urllib.request.OpenerDirector, crumb: str) -> pd.DataFrame:
    base = OPTIONS.format(crumb=crumb)
    first = _get(opener, base)
    horizon = datetime.now(UTC).timestamp() + (VRP_PAPER["dte_range"][1] + 2) * 86_400
    frames = []
    for expiry in first["optionChain"]["result"][0].get("expirationDates", []):
        if expiry > horizon:
            break
        frames.append(chain_rows(_get(opener, f"{base}&date={expiry}")))
    return pd.concat(frames, ignore_index=True) if frames else chain_rows(first)


RETRIES = 3
BACKOFF_S = 60


def with_retry(fn: Callable[[], T], label: str) -> T:
    """Yahoo hiccups are common; one miss would lose the whole week, so retry."""
    for attempt in range(1, RETRIES + 1):
        try:
            return fn()
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as exc:
            print(f"{label}: attempt {attempt}/{RETRIES} failed: {exc}", flush=True)
            if attempt == RETRIES:
                raise
            time.sleep(BACKOFF_S * attempt)
    raise AssertionError("unreachable")


def load_ledger(path: Path) -> pd.DataFrame:
    if path.exists():
        return pd.read_csv(path, dtype={"entry": str, "expiry": str})
    return pd.DataFrame(columns=list(COLUMNS))


def save_ledger(ledger: pd.DataFrame, path: Path) -> None:
    """Write to a temp file and replace, so a crash never truncates the forward record."""
    tmp = path.with_suffix(".csv.tmp")
    ledger.to_csv(tmp, index=False)
    os.replace(tmp, path)


def dry_run() -> None:
    """Setup check on any day: fetch everything, build the fly as of SPY's last bar, and
    print the row that would be logged. Never reads or writes the ledger."""
    opener, crumb = with_retry(_opener, "crumb")
    spy = with_retry(lambda: closes(opener, "SPY", "3mo"), "SPY closes")
    vix = with_retry(lambda: closes(opener, "%5EVIX", "2y"), "VIX closes")
    chain = with_retry(lambda: spy_chain(opener, crumb), "SPY chain")
    day = str(spy.index[-1])
    health = {
        "spy_last_bar": day,
        "vix_last_bar": str(vix.index[-1]),
        "vix_bars": len(vix),
        "chain_rows": len(chain),
        "chain_rows_with_bid": int((chain["bid"] > 0).sum()),
        "expiries": sorted(chain["expiration"].unique().tolist()),
    }
    print(json.dumps({"dry_run": health}), flush=True)
    row = entry_row(day, float(spy.iloc[-1]), chain, vix)
    if row is None:
        print("DRY RUN FAILED: no valid fly from these quotes", flush=True)
        sys.exit(1)
    print(json.dumps({"would_log": row}, default=str), flush=True)


def main() -> None:
    if "--dry-run" in sys.argv[1:]:
        dry_run()
        return
    now = datetime.now(ZoneInfo("America/New_York"))
    path = Path(VRP_PAPER["ledger"])
    path.parent.mkdir(parents=True, exist_ok=True)
    ledger = load_ledger(path)
    opener, crumb = with_retry(_opener, "crumb")
    spy = with_retry(lambda: closes(opener, "SPY", "3mo"), "SPY closes")
    ledger, notes = run_once(
        now,
        ledger,
        spy,
        lambda: with_retry(lambda: closes(opener, "%5EVIX", "2y"), "VIX closes"),
        lambda: with_retry(lambda: spy_chain(opener, crumb), "SPY chain"),
    )
    for note in notes:
        print(note, flush=True)
    save_ledger(ledger, path)
    print(json.dumps({"rows": len(ledger), **verdict(ledger)}))


if __name__ == "__main__":
    main()
