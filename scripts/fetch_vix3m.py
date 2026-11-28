"""CBOE VIX3M daily history (public CSV, no account) -> data/processed/vix3m_1d.parquet.

Raw copy kept at data/raw/cboe/VIX3M_History.csv. Used by studies/vrp_ts.py.
"""

from __future__ import annotations

import urllib.request
from pathlib import Path

from flow_signals.studies.vrp_ts import RAW_VIX3M, vix3m_from_cboe

URL = "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX3M_History.csv"
OUT = Path("data/processed/vix3m_1d.parquet")


def main() -> None:
    RAW_VIX3M.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 (research)"})
    with urllib.request.urlopen(req, timeout=60) as resp:  # follows the cdn-api redirect
        RAW_VIX3M.write_bytes(resp.read())
    frame = vix3m_from_cboe(RAW_VIX3M)
    frame.to_parquet(OUT, index=False)
    print(f"wrote {len(frame)} rows {frame['date'].iloc[0]} -> {frame['date'].iloc[-1]} to {OUT}")


if __name__ == "__main__":
    main()
