"""TradingView alert emails -> daily files for the R5 forward ledger (docs/STARTUPIO_ALERTS.md).

    python scripts/startupio_alert_ingest.py [--inbox D] [--out D] [--drop D] [--stocks D]
                                             [--now ISO]

Reads every gmail_*.jsonl in the inbox (written by an outside agent; no network or credentials
here), dedupes, and rebuilds all outputs from scratch, so the same input gives byte-identical files:
  out/bars.csv, out/conflicts.csv, out/rejects.csv, out/d7b_events.csv, out/status.json
  drop/zz-alerts_<T>, 1D.csv  (newest base export + contiguous ok alert bars; picked by the ledger)
Exit 0 when every expected session of a CONFIGURED ticker is complete and nothing was rejected,
else 3. The other tickers' sessions are still written (bars.csv, status.json "not_configured_*")
but do not trip exit 3.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from flow_signals import preregister_startupio_r2 as R
from flow_signals.startupio import alerts, load

DATA = load.DATA_DIR
PREFIX = "zz-alerts_"
# Tickers whose TradingView alerts (BRAVO, BRAVO2, ECHO; docs/STARTUPIO_ALERTS.md) are set up.
# Add a ticker here when its alerts go live; only these make missing or partial sessions LOUD.
CONFIGURED = ("NVDA",)
BAR_COLS = (
    "ticker",
    "bar_day",
    "status",
    "bravo_message",
    "bravo2_message",
    "echo_message",
    "mountain_message",
    *alerts.CARRIED,
)
CONFLICT_COLS = (
    "ticker",
    "timeframe",
    "indicator",
    "bar_time",
    "kept_message",
    "kept_fired",
    "dropped_message",
    "dropped_fired",
    "columns",
)
REJECT_COLS = ("message_id", "reason", "record")
D7B_COLS = (
    "ticker",
    "timeframe",
    "indicator",
    "bar_time",
    "fired",
    "lag_seconds",
    "message_id",
    *alerts.CARRIED,
)


def read_inbox(folder: Path) -> list[dict[str, Any]]:
    """Messages from every gmail_*.jsonl, first copy of each message id only."""

    seen: dict[str, dict[str, Any]] = {}
    for path in sorted(folder.glob("gmail_*.jsonl")) if folder.exists() else []:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                msg = json.loads(line)
                seen.setdefault(str(msg.get("id", "")), msg)
    return [seen[k] for k in sorted(seen)]


def base_export(ticker: str, drop: Path, stocks: Path) -> tuple[Path, str] | None:
    """The newest of the round-2 export and any human export in the drop folder (by last bar)."""

    cands = (
        [p for p in drop.glob(f"*_{ticker}, 1D*.csv") if not p.name.startswith(PREFIX)]
        if drop.exists()
        else []
    )
    try:
        found = load.find_stock_file(ticker, "1D", stocks)
    except FileNotFoundError:
        found = None
    if found is not None:
        cands.append(found)
    best = None
    for p in cands:
        last = last_day(p)
        if best is None or last > best[1]:
            best = (p, last)
    return best


def last_day(path: Path) -> str:
    lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    return lines[-1].split(",", 1)[0][:10]


def csv_text(cols: tuple[str, ...], rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(cols), lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({c: r.get(c, "") for c in cols})
    return buf.getvalue()


def write_if_changed(path: Path, text: str) -> bool:
    data = text.encode("utf-8")
    if path.exists() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return True


def merged_text(base: Path, rows: list[list[str]]) -> str:
    raw = base.read_text(encoding="utf-8")
    nl = "\r\n" if "\r\n" in raw else "\n"
    body = raw if raw.endswith(nl) else raw + nl
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator=nl)
    w.writerows(rows)
    return body + buf.getvalue()


def bar_row(b: dict[str, Any]) -> dict[str, Any]:
    parts = b["parts"]
    row = {k: b[k] for k in ("ticker", "bar_day", "status")}
    for ind, col in (
        ("BRAVO", "bravo_message"),
        (alerts.RELAY, "bravo2_message"),
        ("ECHO", "echo_message"),
        ("MOUNTAIN", "mountain_message"),
    ):
        row[col] = parts[ind].message_id if ind in parts else ""
    for ind, rec in parts.items():
        if ind != alerts.RELAY:
            row.update(rec.values)
    return row


def run(
    inbox: Path,
    out: Path,
    drop: Path,
    stocks: Path,
    now: datetime,
    tickers: tuple[str, ...],
    configured: tuple[str, ...] | None = None,
) -> int:
    """`configured=None` treats every ticker as configured."""

    msgs = read_inbox(inbox)
    records, rejects = [], []
    for m in msgs:
        rs, js = alerts.parse(str(m.get("body", "")), m)
        records += rs
        rejects += js
    daily_other = [r for r in records if r.timeframe == alerts.DAILY and r.ticker not in tickers]
    rejects += [
        alerts.Reject(r.message_id, f"ticker {r.ticker} not in the R5 universe", r.indicator)
        for r in daily_other
    ]
    records = [r for r in records if r not in daily_other]
    kept, conflicts = alerts.dedupe(records)
    kept, relay_conflicts = alerts.merge_relay(kept)
    conflicts += relay_conflicts
    through = alerts.last_closed_session(now).isoformat()
    bases = {t: b for t in tickers if (b := base_export(t, drop, stocks)) is not None}
    base_last = {t: b[1] for t, b in bases.items()}
    bars = alerts.daily_bars(kept, tickers, base_last, through)
    newest = {}
    for t, (path, last) in sorted(bases.items()):
        tail = alerts.contiguous_tail(bars, t, last, through)
        target = drop / f"{PREFIX}{t}, 1D.csv"
        if tail or target.exists():
            rows = [alerts.alert_row(b["bar_day"], b["parts"], load.COLUMNS) for b in tail]
            write_if_changed(target, merged_text(path, rows))
        newest[t] = tail[-1]["bar_day"] if tail else last
    d7b = [
        {
            "ticker": r.ticker,
            "timeframe": r.timeframe,
            "indicator": r.indicator,
            "bar_time": r.bar_time,
            "fired": r.fired,
            "message_id": r.message_id,
            "lag_seconds": int(
                (alerts.utc_instant(r.fired) - alerts.utc_instant(r.bar_time)).total_seconds()
            ),
            **r.values,
        }
        for r in kept
        if r.timeframe != alerts.DAILY
    ]
    rej = [{"message_id": j.message_id, "reason": j.reason, "record": j.record} for j in rejects]
    rej.sort(key=lambda x: (x["message_id"], x["reason"], x["record"]))
    write_if_changed(out / "bars.csv", csv_text(BAR_COLS, [bar_row(b) for b in bars]))
    write_if_changed(out / "conflicts.csv", csv_text(CONFLICT_COLS, conflicts))
    write_if_changed(out / "rejects.csv", csv_text(REJECT_COLS, rej))
    write_if_changed(out / "d7b_events.csv", csv_text(D7B_COLS, d7b))
    watched = set(tickers if configured is None else configured)

    def listed(state: str, is_watched: bool) -> list[str]:
        return [
            f"{b['ticker']} {b['bar_day']}"
            for b in bars
            if b["status"] == state and (b["ticker"] in watched) == is_watched
        ]

    status = {
        "messages": len(msgs),
        "records": len(records),
        "configured": sorted(watched & set(tickers)),
        "ok": sum(b["status"] == "ok" for b in bars),
        "partial": listed("partial", True),
        "missing": listed("missing", True),
        "not_configured_partial": listed("partial", False),
        "not_configured_missing": listed("missing", False),
        "conflicts": len(conflicts),
        "rejects": len(rej),
        "d7b_events": len(d7b),
        "last_closed_session": through,
        "newest_merged_bar": newest,
    }
    write_if_changed(out / "status.json", json.dumps(status, indent=1, sort_keys=True) + "\n")
    loud = bool(status["partial"] or status["missing"] or rej)
    print(
        f"alerts: {status['messages']} messages, {status['records']} records, "
        f"{status['ok']} ok bars, {len(status['partial'])} partial, "
        f"{len(status['missing'])} missing, {status['conflicts']} conflicts, "
        f"{status['rejects']} rejects, {status['d7b_events']} D7b events; last closed {through}; "
        f"not configured (not loud): {len(status['not_configured_partial'])} partial, "
        f"{len(status['not_configured_missing'])} missing"
        + (" | LOUD: " + "; ".join(status["partial"] + status["missing"])[:500] if loud else "")
    )
    return 3 if loud else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--inbox", default=str(DATA / "alert_inbox"))
    ap.add_argument("--out", default=str(DATA / "alert_ingest"))
    ap.add_argument("--drop", default=str(DATA / "fwd_drop"))
    ap.add_argument("--stocks", default=str(load.STOCKS_DIR))
    ap.add_argument("--now", default=None, help="ISO time (default: now)")
    a = ap.parse_args(argv)
    now = datetime.fromisoformat(a.now) if a.now else datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=alerts.NY)
    return run(Path(a.inbox), Path(a.out), Path(a.drop), Path(a.stocks), now, R.STOCKS, CONFIGURED)


if __name__ == "__main__":
    sys.exit(main())
