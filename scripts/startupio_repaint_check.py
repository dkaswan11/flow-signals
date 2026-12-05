"""Compare two exports of the same symbol/timeframe for repainting.

    python scripts/startupio_repaint_check.py <older.csv> <newer.csv>

Both files are read by position (28 columns). Only bars present in both and already CLOSED in the
older export are compared (its final, possibly partial bar is excluded). For every signal column the
report counts bars whose value differs, flags that appeared (0 -> 1, the repaint signature, reported
as "late-appearing") or disappeared (1 -> 0), and the max absolute numeric difference. Exit code 1
if any flag changed on a closed bar, else 0.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from flow_signals.startupio import load

NUMERIC_SIGNALS = ("flow_level", "flow_value", "dyn_support", "dyn_resistance")


def compare(old_path: Path, new_path: Path) -> tuple[pd.DataFrame, bool]:
    old = load.read_positional(old_path).iloc[:-1]
    new = load.read_positional(new_path)
    m = old.merge(new, on="time", suffixes=("_old", "_new"))
    rows = []
    changed_flags = False
    for col in (*load.FLAGS, *NUMERIC_SIGNALS):
        a, b = m[f"{col}_old"], m[f"{col}_new"]
        if col in load.FLAGS:
            appeared = int(((a == 0) & (b == 1)).sum())
            gone = int(((a == 1) & (b == 0)).sum())
            diff = appeared + gone
            changed_flags |= diff > 0
            max_abs = float(diff > 0)
        else:
            av, bv = a.to_numpy(float), b.to_numpy(float)
            both_nan = np.isnan(av) & np.isnan(bv)
            delta = np.where(
                both_nan, 0.0, np.abs(np.nan_to_num(av, nan=np.inf) - np.nan_to_num(bv, nan=np.inf))
            )
            delta = np.where(np.isinf(delta), 1.0, delta)
            diff = int((delta > 1e-9).sum())
            appeared = gone = 0
            max_abs = float(delta.max()) if len(delta) else 0.0
        rows.append(
            {
                "signal": col,
                "bars_compared": len(m),
                "bars_differ": diff,
                "late_appearing": appeared,
                "disappeared": gone,
                "max_abs_diff": round(max_abs, 6),
                "verdict": "REPAINTS" if diff else "STABLE",
            }
        )
    return pd.DataFrame(rows), changed_flags


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    table, changed = compare(Path(argv[1]), Path(argv[2]))
    print(table.to_string(index=False))
    print(
        "\nRESULT:",
        "flags changed on closed bars (repaint)" if changed else "no flag changed on closed bars",
    )
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
