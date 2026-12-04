"""VPS-1 ledgers under ledgers/vps1/ (gitignored, local records):

- trades.csv: append-only event rows, one when a paper spread opens (event=open) and one when it
  closes (event=close). Columns follow the vault note (trade_id VPS1-YYYYMMDD-n, open_ts, legs,
  credit, nbbo_mid_at_entry, fill_slippage, exit_ts, exit_reason, pnl, vix_pct), plus event,
  mode, expiry, qty and exit_debit so a close row stands alone. Rows are never rewritten.
- decisions.csv: append-only, one row per entry decision (would_place / placed / skip, with the
  reason and the exact order payload). Dry runs write only here.
Writes are atomic: read, append, write a temp file, then os.replace.
"""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path("ledgers/vps1")
TRADE_COLS = (
    "trade_id",
    "event",
    "mode",
    "open_ts",
    "expiry",
    "legs",
    "qty",
    "credit",
    "nbbo_mid_at_entry",
    "fill_slippage",
    "exit_ts",
    "exit_reason",
    "exit_debit",
    "pnl",
    "vix_pct",
)
DECISION_COLS = (
    "ts",
    "mode",
    "action",
    "reason",
    "vix_pct",
    "spot",
    "expiry",
    "short",
    "long",
    "short_delta",
    "credit_mid",
    "limit_prices",
    "order",
)


def _read(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def append_rows(path: Path, cols: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
    """Append-only, atomic: existing rows are written back unchanged before the new ones."""

    existing = _read(path)
    if existing and tuple(existing[0].keys()) != cols:
        raise ValueError(f"{path} has unexpected columns; refusing to write")
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(cols), lineterminator="\n")
    writer.writeheader()
    for row in existing:
        writer.writerow(row)
    for row in rows:
        writer.writerow({c: _cell(row.get(c)) for c in cols})
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(buf.getvalue(), encoding="utf-8", newline="")
    os.replace(tmp, path)


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, separators=(",", ":"))
    return str(value)


def trades(root: Path = ROOT) -> list[dict[str, str]]:
    return _read(root / "trades.csv")


def decisions(root: Path = ROOT) -> list[dict[str, str]]:
    return _read(root / "decisions.csv")


def open_trades(root: Path = ROOT) -> list[dict[str, str]]:
    rows = trades(root)
    closed = {r["trade_id"] for r in rows if r["event"] == "close"}
    return [r for r in rows if r["event"] == "open" and r["trade_id"] not in closed]


def realized_pnl(root: Path = ROOT) -> float:
    return sum(float(r["pnl"] or 0.0) for r in trades(root) if r["event"] == "close")


def next_trade_id(day: date, root: Path = ROOT) -> str:
    stem = f"VPS1-{day:%Y%m%d}-"
    n = sum(1 for r in trades(root) if r["event"] == "open" and r["trade_id"].startswith(stem))
    return f"{stem}{n + 1}"


def log_decision(row: dict[str, Any], root: Path = ROOT) -> None:
    append_rows(root / "decisions.csv", DECISION_COLS, [row])


def log_trade(row: dict[str, Any], root: Path = ROOT) -> None:
    append_rows(root / "trades.csv", TRADE_COLS, [row])
