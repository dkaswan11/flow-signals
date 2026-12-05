"""Forward PAPER ledger for the round-2 survivor H2 R5 (stocks, primary 24). No orders.

    python scripts/startupio_fwd.py [--feed <folder>]

Feed (a): fresh TradingView daily exports dropped into data/startupio/fwd_drop/ (28 columns,
read by position); a ticker without a fresh file uses its round-2 export in data/startupio/stocks/.
The frozen rule (R5: close > Dynamic Resistance x 1.0025, close in the top half of the bar, first
bar of a run; exit at the first pink: Continuation Down or Echo Positive Cross) runs on CLOSED
daily bars only. Hypothetical fills are the NEXT bar's open in the export, net of the round-2
cost tier. ledgers/startupio_fwd/trades.csv is append-only, one event row per status change,
keyed by (ticker, signal day, status); a rerun adds nothing new. IDs: SUFWD-YYYYMMDD-n.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import date
from pathlib import Path

import numpy as np

from flow_signals import preregister_startupio_r2 as R
from flow_signals.startupio import atoms, load, r2

LEDGER = Path("ledgers/startupio_fwd")
FEED = load.DATA_DIR / "fwd_drop"
START = "2026-12-04"
RULE = ("R5", 0.0025, 0.5)
COLS = (
    "id",
    "ticker",
    "signal_day",
    "entry_day",
    "entry_px",
    "exit_signal_day",
    "exit_day",
    "exit_px",
    "net_pnl",
    "status",
    "source",
)


def latest_export(ticker: str, feed: Path) -> tuple[load.Export, str] | None:
    fresh = sorted(feed.glob(f"*_{ticker}, 1D*.csv")) if feed.exists() else []
    if fresh:
        return load.load_path(fresh[-1], ticker, "1D"), fresh[-1].name
    try:
        return load.load(ticker, "1D"), "round2 export"
    except FileNotFoundError:
        return None


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def append_rows(path: Path, rows: list[dict]) -> None:
    """Append-only, atomic: existing rows are rewritten unchanged before the new ones."""

    old = read_csv(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(COLS), lineterminator="\n")
        w.writeheader()
        w.writerows(old)
        w.writerows({c: row.get(c, "") for c in COLS} for row in rows)
    os.replace(tmp, path)


def trades_for(b: atoms.Bars) -> list[dict]:
    sig = atoms.author_signal(b, RULE)
    pink = b.events["cont_down"] | b.events["pos_cross"]
    cost = r2.costs(b, 1).per_side
    out, i = [], 0
    days = list(b.day)
    while i < b.n:
        if not sig[i] or days[i] < START:
            i += 1
            continue
        row = {"signal_day": days[i], "status": "pending_entry"}
        if i + 1 < b.n:
            e = b.o[i + 1]
            row.update(entry_day=days[i + 1], entry_px=round(e, 4), status="open")
            j = next((k for k in range(i + 1, b.n) if pink[k]), None)
            if j is not None:
                row["exit_signal_day"] = days[j]
                if j + 1 < b.n:
                    x = b.o[j + 1]
                    pnl = x / e - 1.0 - 2 * cost
                    row.update(
                        exit_day=days[j + 1],
                        exit_px=round(x, 4),
                        net_pnl=round(pnl, 5),
                        status="closed",
                    )
                    i = j + 1
                else:
                    row["status"] = "exit_pending"
                    i = b.n
            else:
                i = b.n
        else:
            i = b.n
        out.append(row)
    return out


def trade_id(ticker: str, signal_day: str, rows: list[dict]) -> str:
    """Same id for every event row of one trade; numbered per signal day."""

    same = [r["id"] for r in rows if r["ticker"] == ticker and r["signal_day"] == signal_day]
    if same:
        return same[0]
    n = len({r["ticker"] for r in rows if r["signal_day"] == signal_day})
    return f"SUFWD-{signal_day.replace('-', '')}-{n + 1}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--feed", default=str(FEED))
    ap.add_argument("--root", default=str(LEDGER))
    args = ap.parse_args(argv)
    root, feed = Path(args.root), Path(args.feed)
    path = root / "trades.csv"
    known = {(r["ticker"], r["signal_day"], r["status"]) for r in read_csv(path)}
    new, lines, last_bar = [], [], ""
    for t in R.STOCKS:
        got = latest_export(t, feed)
        if got is None:
            continue
        ex, source = got
        b = atoms.from_export(ex)
        last_bar = max(last_bar, str(b.day[-1]))
        for row in trades_for(b):
            key = (t, row["signal_day"], row["status"])
            if key in known:
                continue
            new.append(
                {
                    "id": trade_id(t, row["signal_day"], read_csv(path) + new),
                    "ticker": t,
                    "source": source,
                    **row,
                }
            )
            lines.append(f"{t}: {row['status']} (signal {row['signal_day']})")
    if new:
        append_rows(path, new)
    rows = read_csv(path)
    closed = [float(r["net_pnl"]) for r in rows if r["status"] == "closed" and r["net_pnl"]]
    today = date.today().isoformat()
    report = [
        f"Startup.io forward PAPER ledger (H2 R5, primary 24) {today}; "
        f"newest bar in feed {last_bar or 'none'}",
        f"rows {len(rows)}; closed {len(closed)}; mean net {np.mean(closed) * 1e4:.1f} bp"
        if closed
        else f"rows {len(rows)}; no closed trades yet",
        *(lines or ["no new events"]),
        "No orders are sent; fills are hypothetical next-open prices from the exports.",
    ]
    out = Path("reports/startupio_fwd")
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{today}.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
