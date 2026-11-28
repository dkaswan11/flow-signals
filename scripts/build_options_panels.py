"""Build equity and options panels from files already on disk. No network."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from flow_signals.data.cboe import parse_equity_pc
from flow_signals.data.yahoo import bars_from_chart

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "processed"


def main() -> None:
    raw = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/flow-data")
    skew_path = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("/tmp/skew.csv")
    OUT.mkdir(parents=True, exist_ok=True)
    frames = []
    for path in sorted((raw / "stocks").glob("*-1d.json")):
        symbol = path.name.split("-")[0]
        frames.append(bars_from_chart(json.loads(path.read_text()), symbol))
    bars = pd.concat(frames, ignore_index=True)
    bars.to_parquet(OUT / "us_equity_1d.parquet", index=False)
    pc_text = (raw / "cboe" / "equitypc.csv").read_text(encoding="utf-8", errors="replace")
    pc = parse_equity_pc(pc_text)
    pc.to_parquet(OUT / "cboe_equity_pc.parquet", index=False)
    skew = pd.read_csv(skew_path)
    skew.to_parquet(OUT / "options_skew.parquet", index=False)
    print(
        json.dumps(
            {
                "bars": int(len(bars)),
                "pc": int(len(pc)),
                "pc_end": str(pc["date"].iloc[-1]),
                "skew_symbols": sorted(skew["act_symbol"].unique().tolist()),
                "skew_rows": int(len(skew)),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
