"""TPC-1 ledgers under ledgers/tpc1/ (gitignored, append-only, atomic writes):

setups.csv (every candidate every day), outcomes.csv (filled later for every setup),
trades.csv (paper events: submitted/open/close), daily.csv, decisions.csv (every run's
would_place / placed / skip rows), iv_archive.csv (daily ATM IV per symbol for a later IV rank)
and run.json (rules version, rules sha256, universe, calendar hash, git commit).
Rows keyed by setup_id / trade_id / date are written once; a rerun of the same day adds nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from flow_signals.tpc1.calendar import calendar_hash
from flow_signals.tpc1.greektags import TAG_COLS
from flow_signals.tpc1.outcomes import OUTCOME_COLS
from flow_signals.tpc1.rules import RULES, RULES_VERSION, UNIVERSE
from flow_signals.vps1.ledger import _git_commit, append_rows, read_csv

ROOT = Path("ledgers/tpc1")
SETUP_COLS = (
    "date",
    "setup_id",
    "symbol",
    "grade",
    "score",
    "G",
    "T",
    "C1",
    "C2",
    "C3",
    "C4",
    "C5",
    "C6",
    "rsi2",
    "sma200_dist",
    "mom12_1",
    "vix",
    "vix_ratio",
    "vrp",
    "rs63",
    "breadth",
    "sma50_dist",
    "atr14",
    "vol_ratio",
    "close",
    "gex",
    "capvol",
    "div14",
    "gex_pos",
    "gex_neg",
    "iv_stress",
    "opex_week",
    "opex_thu_fri",
    "dte_opex",
    "dow",
    *TAG_COLS,
    "taken",
    "skip_reason",
    "shares",
    "size_mult",
)
TRADE_COLS = (
    "trade_id",
    "setup_id",
    "event",
    "mode",
    "order_id",
    "symbol",
    "shares",
    "entry_ts",
    "entry_px",
    "open_px",
    "slippage_bp",
    "stop",
    "target",
    "exit_ts",
    "exit_px",
    "exit_reason",
    "R_net",
    "pnl",
)
DAILY_COLS = (
    "date",
    "equity",
    "open_positions",
    "new_A",
    "new_B",
    "new_N",
    "day_pnl",
    "dd",
    "limits_hit",
)
DECISION_COLS = ("ts", "rules", "mode", "command", "action", "symbol", "reason", "order")
IV_COLS = ("date", "symbol", "atm_iv")


def rules_fingerprint() -> dict[str, Any]:
    payload = json.dumps({"rules": RULES, "universe": UNIVERSE}, sort_keys=True, default=str)
    return {
        "rules_version": RULES_VERSION,
        "rules_sha256": hashlib.sha256(payload.encode()).hexdigest(),
        "universe": list(UNIVERSE),
        "calendar_sha256": calendar_hash(),
    }


def freeze_run(root: Path = ROOT) -> str | None:
    """Write run.json on the first run; afterwards report (and block entries on) any change."""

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
    changed = [k for k in want if have.get(k) != want[k]]
    return f"run.json differs ({', '.join(changed)}): rules are frozen" if changed else None


def append_new(path: Path, cols: tuple[str, ...], rows: list[dict[str, Any]], key: str) -> int:
    seen = {r[key] for r in read_csv(path)}
    fresh = [r for r in rows if str(r[key]) not in seen]
    if fresh:
        append_rows(path, cols, fresh)
    return len(fresh)


def setups(root: Path = ROOT) -> list[dict[str, str]]:
    return read_csv(root / "setups.csv")


def setups_on(day: str, root: Path = ROOT) -> list[dict[str, str]]:
    return [r for r in setups(root) if r["date"] == day]


def trades(root: Path = ROOT) -> list[dict[str, str]]:
    return read_csv(root / "trades.csv")


def latest_by_trade(root: Path = ROOT) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for r in trades(root):
        out[r["trade_id"]] = r
    return out


def open_positions(root: Path = ROOT) -> list[dict[str, str]]:
    return [
        r
        for r in latest_by_trade(root).values()
        if r["event"] in ("open", "exit_pending", "exit_sent")
    ]


def realized_pnl(root: Path = ROOT) -> float:
    return sum(float(r["pnl"] or 0.0) for r in trades(root) if r["event"] == "close")


def trade_id(day: date, symbol: str) -> str:
    return f"TPC1-T-{day:%Y%m%d}-{symbol}-1"


def log_trade(row: dict[str, Any], root: Path = ROOT) -> None:
    append_rows(root / "trades.csv", TRADE_COLS, [row])


def log_decision(row: dict[str, Any], root: Path = ROOT) -> None:
    append_rows(root / "decisions.csv", DECISION_COLS, [{"rules": RULES_VERSION, **row}])


def write_outcomes(rows: list[dict[str, Any]], root: Path = ROOT) -> int:
    return append_new(root / "outcomes.csv", OUTCOME_COLS, rows, "setup_id")


def write_daily(row: dict[str, Any], root: Path = ROOT) -> int:
    return append_new(root / "daily.csv", DAILY_COLS, [row], "date")


def archive_iv(rows: list[dict[str, Any]], root: Path = ROOT) -> None:
    have = {(r["date"], r["symbol"]) for r in read_csv(root / "iv_archive.csv")}
    fresh = [r for r in rows if (r["date"], r["symbol"]) not in have]
    if fresh:
        append_rows(root / "iv_archive.csv", IV_COLS, fresh)


def iv_history(symbol: str, before: str, root: Path = ROOT) -> list[float]:
    return [
        float(r["atm_iv"])
        for r in read_csv(root / "iv_archive.csv")
        if r["symbol"] == symbol and r["date"] < before and r["atm_iv"] not in ("", "NA")
    ]
