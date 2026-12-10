"""Repaint check: values captured by alerts at bar close vs a LATER human export of the same bars.

    python scripts/startupio_alert_repaint.py [--bars alert_ingest/bars.csv] [--drop D] [--stocks D]

For each ticker, the later export is the newest human file in the drop folder (not zz-alerts_*),
else the round-2 export. Only carried columns are compared, on bars present in both. Per column:
bars compared, bars that differ, flags that appeared later (0 -> 1, the repaint signature),
flags that disappeared (1 -> 0) and the max absolute numeric difference. Exit 1 if any flag changed.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Any

import numpy as np

from flow_signals.startupio import alerts, load

DATA = load.DATA_DIR
PREFIX = "zz-alerts_"


def later_export(ticker: str, drop: Path, stocks: Path) -> Path | None:
    human = (
        sorted(p for p in drop.glob(f"*_{ticker}, 1D*.csv") if not p.name.startswith(PREFIX))
        if drop.exists()
        else []
    )
    if human:
        return human[-1]
    try:
        return load.find_stock_file(ticker, "1D", stocks)
    except FileNotFoundError:
        return None


def _num(x: str) -> float:
    return float(x) if x not in ("", None) else float("nan")


def compare(
    bars: list[dict[str, str]], drop: Path, stocks: Path
) -> tuple[list[dict[str, Any]], bool]:
    stats = {
        c: {
            "column": c,
            "compared": 0,
            "differ": 0,
            "appeared": 0,
            "disappeared": 0,
            "max_abs_diff": 0.0,
        }
        for c in alerts.CARRIED
    }
    by_ticker: dict[str, list[dict[str, str]]] = {}
    for b in bars:
        if b["status"] in ("ok", "partial"):
            by_ticker.setdefault(b["ticker"], []).append(b)
    for t, rows in sorted(by_ticker.items()):
        path = later_export(t, drop, stocks)
        if path is None:
            continue
        f = load.read_positional(path)
        f["day"] = f["time"].str[:10]
        ex = f.set_index("day")
        for b in rows:
            if b["bar_day"] not in ex.index:
                continue
            e = ex.loc[b["bar_day"]]
            for c in alerts.CARRIED:
                if b.get(c, "") == "":
                    continue
                s = stats[c]
                s["compared"] += 1
                a, x = _num(b[c]), float(e[c]) if e[c] == e[c] else float("nan")
                if c in alerts.FLAG_COLUMNS and c != "flow_level":
                    if int(a) != int(x):
                        s["differ"] += 1
                        s["appeared" if x > a else "disappeared"] += 1
                    continue
                if np.isnan(a) and np.isnan(x):
                    continue
                d = abs(a - x) if not (np.isnan(a) or np.isnan(x)) else float("inf")
                if d > 1e-9:
                    s["differ"] += 1
                    s["max_abs_diff"] = max(s["max_abs_diff"], d)
    out = list(stats.values())
    changed = any(s["appeared"] or s["disappeared"] for s in out)
    return out, changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars", default=str(DATA / "alert_ingest" / "bars.csv"))
    ap.add_argument("--drop", default=str(DATA / "fwd_drop"))
    ap.add_argument("--stocks", default=str(load.STOCKS_DIR))
    a = ap.parse_args(argv)
    with Path(a.bars).open(encoding="utf-8", newline="") as fh:
        bars = list(csv.DictReader(fh))
    stats, changed = compare(bars, Path(a.drop), Path(a.stocks))
    print("column,compared,differ,appeared,disappeared,max_abs_diff")
    for s in stats:
        print(
            f"{s['column']},{s['compared']},{s['differ']},{s['appeared']},{s['disappeared']},{s['max_abs_diff']:.6g}"
        )
    print(
        "RESULT:",
        "flags changed after the alert (repaint)" if changed else "no flag changed after the alert",
    )
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main())
