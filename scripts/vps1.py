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
from datetime import UTC, datetime
from pathlib import Path

from flow_signals.book import state
from flow_signals.data.alpaca import load_keys
from flow_signals.vps1 import context, ledger, runner
from flow_signals.vps1.broker import PaperBroker

APPROVAL = "PAPER_ORDERS_APPROVED"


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
    ap.add_argument("--tpc-root", help="TPC-1 ledger folder: apply the combined book caps")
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
        check = state.vps_check(Path(args.tpc_root), root) if args.tpc_root else None
        row = runner.entry(
            now,
            broker,
            root,
            any_day=args.any_day,
            ignore_events=args.ignore_events,
            risk_check=check,
        )
        print(json.dumps(row, indent=1, default=str), flush=True)
    elif args.command == "manage":
        market = context.build(now, broker, with_chain=False).market
        print(
            json.dumps(runner.manage(now, broker, root, market=market), indent=1, default=str),
            flush=True,
        )
    else:
        market = context.build(now, broker, with_chain=False).market
        print(runner.report(now, broker, root, market), flush=True)
    order_calls = [c for c in broker.calls if "/v2/orders" in c[1]]
    print(
        f"order endpoint calls this run: {len(order_calls)} "
        f"(mode: {'dry run' if dry else 'paper'})",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
