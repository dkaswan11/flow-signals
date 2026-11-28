"""Forward paper ledger for vrp_fly_vix. Local file only: no broker, no orders, no keys.

Run after 16:15 ET. On the first NYSE session of an ISO week it logs that week's fly
(whether or not the VIX gate is on, so the ungated comparison stays available). Every
run settles rows whose expiry has passed. Quotes: Yahoo options and chart (research-only,
free, no account). Ledger: data/paper/vrp_ledger.csv (committed as the forward record).

Usage: python scripts/paper_vrp.py [--force]
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from flow_signals.calendar import is_trading_day
from flow_signals.data.yahoo import bars_from_chart
from flow_signals.paper_vrp import COLUMNS, chain_rows, entry_row, settle, verdict
from flow_signals.preregister import VRP_PAPER

UA = {"User-Agent": "Mozilla/5.0"}
CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range={rng}&interval=1d"
OPTIONS = "https://query2.finance.yahoo.com/v7/finance/options/SPY?crumb={crumb}"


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


def _first_session_of_week(day: str) -> bool:
    ts = pd.Timestamp(day)
    monday = ts - pd.Timedelta(days=ts.day_of_week)
    earlier = pd.date_range(monday, ts - pd.Timedelta(days=1), freq="D").strftime("%Y-%m-%d")
    return is_trading_day(day) and not any(is_trading_day(d) for d in earlier)


def main() -> None:
    force = "--force" in sys.argv
    now = datetime.now(ZoneInfo("America/New_York"))
    today = now.strftime("%Y-%m-%d")
    path = Path(VRP_PAPER["ledger"])
    path.parent.mkdir(parents=True, exist_ok=True)
    ledger = (
        pd.read_csv(path, dtype={"entry": str, "expiry": str})
        if path.exists()
        else (pd.DataFrame(columns=list(COLUMNS)))
    )
    opener, crumb = _opener()
    spy = closes(opener, "SPY", "3mo")
    after_close = now.hour * 60 + now.minute >= 16 * 60 + 15
    due = _first_session_of_week(today) and after_close and today not in set(ledger["entry"])
    if (due or force) and spy.index[-1] == today:
        vix = closes(opener, "%5EVIX", "2y")
        row = entry_row(today, float(spy.iloc[-1]), spy_chain(opener, crumb), vix)
        print(json.dumps({"logged": row is not None, "entry": today, **(row or {})}, default=str))
        if row is not None:
            ledger = pd.concat([ledger, pd.DataFrame([row])], ignore_index=True)
    ledger = settle(ledger, spy)
    ledger.to_csv(path, index=False)
    print(json.dumps({"rows": len(ledger), **verdict(ledger)}))


if __name__ == "__main__":
    main()
