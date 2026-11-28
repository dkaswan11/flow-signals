"""Post-hoc diagnostics for carry_1d (NOT part of the frozen verdict; docs/CARRY.md).

The frozen bar judged a market-neutral strategy against zero-rate cash. This adds what
that bar left out: excess return over 13-week T-bills (US Treasury daily bill rates,
public CSV) at realistic capital (spot notional + perp margin), drawdowns, worst
30 days, the largest 30-day rally (short-perp margin stress) and P&L by year.
Writes reports/carry_diagnostics.json.
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from flow_signals.preregister import CARRY
from flow_signals.studies.carry import DATA, symbol_study

TREASURY = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{y}/all?type=daily_treasury_bill_rates"
    "&field_tdr_date_value={y}&page&_format=csv"
)
RAW = Path("data/raw/treasury")
CAPITAL_MULTIPLES = (1.0, 1.33, 1.5)  # notional; + 1/3 margin (3x); + 1/2 margin (2x)


def tbill_rate(start: str, end: str) -> float:
    frames = []
    for year in range(int(start[:4]), int(end[:4]) + 1):
        path = RAW / f"bills_{year}.csv"
        if not path.exists():
            RAW.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(TREASURY.format(y=year), headers={"User-Agent": "x"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                path.write_bytes(resp.read())
        frames.append(pd.read_csv(path))
    tb = pd.concat(frames)
    tb["date"] = pd.to_datetime(tb["Date"], format="%m/%d/%Y").dt.strftime("%Y-%m-%d")
    tb = tb[(tb["date"] >= start) & (tb["date"] <= end)]
    return float(tb["13 WEEKS COUPON EQUIVALENT"].astype(float).mean()) / 100.0


def main() -> None:
    data = pd.read_parquet(DATA)
    out: dict = {"note": "post-hoc diagnostics; the frozen verdict is in reports/carry.json"}
    for sym in CARRY["symbols"]:
        part = data[data["symbol"] == sym]
        st = symbol_study(part, CARRY)
        r, days = st["_series"]["1x"], st["_series"]["days"]
        rf = tbill_rate(str(days[0]), str(days[-1]))
        eq = np.cumsum(r)
        spot = part[part["date"] >= str(days[0])]["spot_close"].to_numpy(float)
        cells = {}
        for cap in CAPITAL_MULTIPLES:
            exc = r / cap - rf / 365.0
            cells[f"capital_{cap:.2f}x"] = {
                "ann_return": round(float(np.mean(r)) * 365 / cap, 4),
                "excess_over_tbill": round(float(np.mean(r)) * 365 / cap - rf, 4),
                "excess_sharpe": round(float(exc.mean() / exc.std(ddof=1) * np.sqrt(365)), 2),
            }
        by_year = pd.Series(r, index=pd.to_datetime(days)).groupby(lambda t: t.year).sum()
        out[sym] = {
            "tbill_13w_mean": round(rf, 4),
            **cells,
            "max_drawdown": round(float((np.maximum.accumulate(eq) - eq).max()), 4),
            "worst_day": round(float(r.min()), 4),
            "worst_30d": round(float(pd.Series(r).rolling(30).sum().min()), 4),
            "max_30d_spot_rally": round(float(np.max(spot[30:] / spot[:-30] - 1)), 3),
            "by_year": {str(k): round(float(v), 4) for k, v in by_year.items()},
        }
    Path("reports/carry_diagnostics.json").write_text(json.dumps(out, indent=2), "utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
