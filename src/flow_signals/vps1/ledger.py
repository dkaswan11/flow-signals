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
import hashlib
import io
import json
import os
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from flow_signals.vps1.select import SpreadGreeks

ROOT = Path("ledgers/vps1")
RULES_VERSION = "VPS-1 v1.1"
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
    "entry_delta",
    "entry_gamma",
    "entry_theta",
    "entry_vega",
    "entry_iv",
    "entry_vix",
    "put_wall",
    "flip",
    "gates_json",
    "exit_rule",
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
DECISION_V11_COLS = (
    "ts",
    "rules",
    "mode",
    "action",
    "reason",
    "gates",
    "vix",
    "vix_pct",
    "vix_ratio",
    "vrp",
    "gex",
    "spot",
    "low20",
    "put_wall",
    "flip",
    "expiry",
    "short",
    "long",
    "short_delta_own",
    "short_delta_vendor",
    "short_iv",
    "credit_mid",
    "limit_prices",
    "position_greeks",
    "notes",
    "order",
)


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def append_rows(path: Path, cols: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
    """Append-only, atomic: existing rows are written back unchanged before the new ones."""

    existing = read_csv(path)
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
    return read_csv(root / "trades.csv")


def decisions(root: Path = ROOT) -> list[dict[str, str]]:
    """v1.1 decisions; before the first v1.1 run, the v1.0 file (read only)."""

    v11 = read_csv(root / "decisions_v11.csv")
    return v11 or read_csv(root / "decisions.csv")


def entry_greeks(row: dict[str, str]) -> SpreadGreeks:
    def f(key: str) -> float:
        try:
            return float(row.get(key) or 0.0)
        except ValueError:
            return 0.0

    return SpreadGreeks(f("entry_delta"), f("entry_gamma"), f("entry_vega"), f("entry_theta"))


def rules_fingerprint() -> dict[str, Any]:
    from flow_signals.vps1.events import COVERED_THROUGH, CPI_DAYS, FOMC_DAYS
    from flow_signals.vps1.gates import V11
    from flow_signals.vps1.rules import RULES

    payload = json.dumps(
        {
            "rules": RULES,
            "v11": V11,
            "fomc": FOMC_DAYS,
            "cpi": CPI_DAYS,
            "covered": COVERED_THROUGH,
        },
        default=str,
        sort_keys=True,
    )
    return {
        "rules_version": RULES_VERSION,
        "rules_sha256": hashlib.sha256(payload.encode()).hexdigest(),
    }


def freeze_run(root: Path = ROOT) -> str | None:
    """Write run.json on the first v1.1 run; afterwards refuse entries if the rules changed."""

    path = root / "run.json"
    want = rules_fingerprint()
    if not path.exists():
        root.mkdir(parents=True, exist_ok=True)
        frozen = {
            **want,
            "frozen_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "git_commit": _git_commit(),
        }
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(frozen, indent=1), encoding="utf-8")
        os.replace(tmp, path)
        return None
    have = json.loads(path.read_text(encoding="utf-8"))
    if have.get("rules_sha256") != want["rules_sha256"]:
        return "rules differ from the frozen run.json (v1.1 is frozen; a change needs a new run)"
    return None


def _git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=10
        )
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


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


def opened_on(day: date, root: Path = ROOT) -> str | None:
    """The first spread opened on `day` (trade ids VPS1-YYYYMMDD-n), even if it has closed since."""

    stem = f"VPS1-{day:%Y%m%d}-"
    ids = [
        r["trade_id"]
        for r in trades(root)
        if r["event"] == "open" and r["trade_id"].startswith(stem)
    ]
    return ids[0] if ids else None


def log_decision(row: dict[str, Any], root: Path = ROOT) -> None:
    append_rows(root / "decisions_v11.csv", DECISION_V11_COLS, [row])


def log_trade(row: dict[str, Any], root: Path = ROOT) -> None:
    append_rows(root / "trades.csv", TRADE_COLS, [row])
