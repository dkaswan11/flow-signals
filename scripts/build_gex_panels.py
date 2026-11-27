"""Build the GEX Phase A panels from files already on disk. No network.

Inputs: data/raw/gex/DIX.csv (squeezemetrics.com/monitor/static/DIX.csv) and
data/raw/stocks/VIX-1d.json (Yahoo chart for ^VIX, research-only).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from flow_signals.data.squeeze import parse_dix
from flow_signals.data.yahoo import bars_from_chart

OUT = Path("data/processed")


def main() -> None:
    raw = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/raw")
    OUT.mkdir(parents=True, exist_ok=True)
    dix = parse_dix((raw / "gex" / "DIX.csv").read_text(encoding="utf-8"))
    dix.to_parquet(OUT / "gex_dix.parquet", index=False)
    vix = bars_from_chart(json.loads((raw / "stocks" / "VIX-1d.json").read_text()), "VIX")
    vix[["date", "open", "high", "low", "close"]].to_parquet(OUT / "vix_1d.parquet", index=False)
    print(
        json.dumps(
            {
                "dix_rows": len(dix),
                "dix_span": [dix["date"].iloc[0], dix["date"].iloc[-1]],
                "vix_rows": len(vix),
                "vix_span": [vix["date"].iloc[0], vix["date"].iloc[-1]],
            }
        )
    )


if __name__ == "__main__":
    main()
