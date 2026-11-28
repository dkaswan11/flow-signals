"""Archive today's OCC open interest for the GEX Phase C history. No orders, no keys.

Writes data/raw/gex/occ/<fetch date>/<SYMBOL>.txt (raw, local only) and
data/archive/occ/<fetch date>/<SYMBOL>.parquet (parsed, committed so the history lasts). IV for
the same session can be joined later from the DoltHub option_chain table, which keeps
history, so only OI must be captured on the day. Run once per trading day before 09:30 ET.
"""

from __future__ import annotations

import json
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from flow_signals.calendar import is_trading_day
from flow_signals.data.occ import parse_series_search

URL = "https://marketdata.theocc.com/series-search?symbolType=U&symbol={symbol}"
SYMBOLS = ("SPY", "QQQ")
OUT = Path("data/raw/gex/occ")
ARCHIVE = Path("data/archive/occ")


def main() -> None:
    now = datetime.now(ZoneInfo("America/New_York"))
    if not is_trading_day(now.strftime("%Y-%m-%d")) and "--force" not in sys.argv:
        print(json.dumps({"skipped": now.strftime("%Y-%m-%d"), "reason": "not an NYSE session"}))
        return
    folder = OUT / now.strftime("%Y-%m-%d")
    folder.mkdir(parents=True, exist_ok=True)
    keep = ARCHIVE / now.strftime("%Y-%m-%d")
    keep.mkdir(parents=True, exist_ok=True)
    for symbol in [a for a in sys.argv[1:] if not a.startswith("--")] or SYMBOLS:
        req = urllib.request.Request(
            URL.format(symbol=symbol), headers={"User-Agent": "flow-signals-research"}
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            text = resp.read().decode("utf-8", errors="replace")
        (folder / f"{symbol}.txt").write_text(text, encoding="utf-8")
        frame, skipped = parse_series_search(text, symbol)
        frame["fetched_at"] = now.isoformat()
        frame.to_parquet(keep / f"{symbol}.parquet", index=False)
        print(
            json.dumps(
                {
                    "symbol": symbol,
                    "rows": len(frame),
                    "adjusted_skipped": skipped,
                    "total_oi": float(frame["open_interest"].sum()),
                    "archive": str(keep),
                }
            )
        )


if __name__ == "__main__":
    main()
