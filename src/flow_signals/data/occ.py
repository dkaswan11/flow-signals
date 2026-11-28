"""OCC series-search open interest (public, no account; OCC terms: no commercial use).

https://marketdata.theocc.com/series-search?symbolType=U&symbol=SPY returns one row per
(expiry, strike) with call and put OI as of the prior close. The file carries no OI
date, so the caller records when it was fetched. Adjusted roots (e.g. 2SPY) are skipped.
"""

from __future__ import annotations

import pandas as pd


def parse_series_search(text: str, root: str) -> tuple[pd.DataFrame, int]:
    """Return (rows, n_adjusted_skipped). Columns: expiration, strike, right, open_interest."""
    out: list[tuple[str, float, str, float]] = []
    skipped = 0
    for line in text.splitlines():
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) < 10 or not parts[2].isdigit():
            continue
        symbol = parts[0]
        if symbol != root:
            skipped += 1
            continue
        year, month, day = int(parts[2]), int(parts[3]), int(parts[4])
        strike = int(parts[5]) + int(parts[6]) / 1000.0
        flags = parts[7].split()
        expiry = f"{year:04d}-{month:02d}-{day:02d}"
        call_oi, put_oi = float(parts[8] or 0), float(parts[9] or 0)
        if "C" in flags:
            out.append((expiry, strike, "C", call_oi))
        if "P" in flags:
            out.append((expiry, strike, "P", put_oi))
    frame = pd.DataFrame(out, columns=["expiration", "strike", "right", "open_interest"])
    return frame, skipped
