"""VPS-1 SPY put credit spread on Alpaca PAPER (docs/VPS1.md). Dry run is the default.

    python scripts/vps1.py enter  [--paper-orders] [--any-day] [--ignore-events]
    python scripts/vps1.py manage [--paper-orders]
    python scripts/vps1.py report

- Without --paper-orders nothing is ever sent to an order endpoint: the broker refuses every
  /v2/orders call in dry run, and only ledgers/vps1/decisions.csv and the report are written.
- --paper-orders also needs the file ledgers/vps1/PAPER_ORDERS_APPROVED (created by hand once
  David approves paper orders). Without it the run exits 3 and sends nothing.
- --any-day and --ignore-events are dry-run diagnostics: evaluate on a non-Monday, or show the
  order the event filter would otherwise block.
- Keys come from .env.alpaca through flow_signals.data.alpaca.load_keys and are never printed.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from flow_signals.data.alpaca import load_keys
from flow_signals.data.yahoo import bars_from_chart
from flow_signals.vps1 import ledger, runner
from flow_signals.vps1.broker import PaperBroker

VIX_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/%5EVIX?range=2y&interval=1d"
APPROVAL = "PAPER_ORDERS_APPROVED"


def vix_closes() -> pd.Series:
    """Daily VIX closes (Yahoo chart, keyless), as the VRP ledger uses. Empty on failure:
    the VIX gate then fails closed."""

    try:
        req = urllib.request.Request(VIX_CHART, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            bars = bars_from_chart(json.loads(resp.read()), "^VIX")
        return bars.set_index("date")["close"].astype(float).sort_index()
    except (OSError, ValueError, KeyError) as exc:
        print(f"VIX download failed ({exc}); the gate fails closed", flush=True)
        return pd.Series(dtype=float)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=("enter", "manage", "report"))
    ap.add_argument(
        "--paper-orders", action="store_true", help="send PAPER orders (approval file needed)"
    )
    ap.add_argument(
        "--any-day", action="store_true", help="dry-run diagnostic: ignore the Monday rule"
    )
    ap.add_argument("--ignore-events", action="store_true", help="dry-run diagnostic only")
    ap.add_argument("--root", default=str(ledger.ROOT))
    args = ap.parse_args(argv)
    root = Path(args.root)
    dry = not args.paper_orders
    if not dry and not (root / APPROVAL).exists():
        print(
            f"refusing paper orders: {root / APPROVAL} does not exist (David's approval)",
            flush=True,
        )
        return 3
    if not dry and (args.any_day or args.ignore_events):
        print("refusing: --any-day/--ignore-events are dry-run diagnostics", flush=True)
        return 3
    keys = load_keys()
    if keys is None:
        print("no Alpaca paper keys found (.env.alpaca); nothing done", flush=True)
        return 2
    broker = PaperBroker(keys, dry_run=dry)
    now = datetime.now(UTC)
    if args.command == "enter":
        row = runner.entry(now, broker, vix_closes(), root, any_day=args.any_day,
                           ignore_events=args.ignore_events)  # fmt: skip
        print(json.dumps(row, indent=1, default=str), flush=True)
    elif args.command == "manage":
        print(json.dumps(runner.manage(now, broker, root), indent=1, default=str), flush=True)
    else:
        print(runner.report(now, broker, root), flush=True)
    order_calls = [c for c in broker.calls if "/v2/orders" in c[1]]
    print(
        f"order endpoint calls this run: {len(order_calls)} "
        f"(mode: {'dry run' if dry else 'paper'})",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
