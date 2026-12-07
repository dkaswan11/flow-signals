"""TPC-1 trend-pullback confluence on Alpaca PAPER (docs/TPC1.md). Dry run is the default.

    python scripts/tpc1.py scan                   # weekdays ~16:20 ET: grade, log, plan entries
    python scripts/tpc1.py enter  [--paper-orders] # 09:25 ET: market-on-open orders
    python scripts/tpc1.py manage [--paper-orders] # 09:35 and 15:55 ET: fills, exits
    python scripts/tpc1.py report                  # ~18:30 ET: ONE combined report (TPC-1 + VPS-1)

- Without --paper-orders nothing is ever sent to an order endpoint (the broker refuses every
  /v2/orders call in dry run, before any network call).
- --paper-orders also needs ledgers/tpc1/PAPER_ORDERS_APPROVED (created by hand once David
  approves). Without it the run exits 3 and sends nothing.
- Keys come from .env.alpaca through flow_signals.data.alpaca.load_keys and are never printed.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from flow_signals.book import report as breport
from flow_signals.data.alpaca import load_keys
from flow_signals.tpc1 import data, ledger, runner
from flow_signals.tpc1.greektags import ChainData
from flow_signals.vps1 import context
from flow_signals.vps1 import ledger as vledger
from flow_signals.vps1.broker import PaperBroker

APPROVAL = "PAPER_ORDERS_APPROVED"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=("scan", "enter", "manage", "report"))
    ap.add_argument("--paper-orders", action="store_true", help="send PAPER orders (approval)")
    ap.add_argument("--no-chain", action="store_true", help="skip option-chain tags (NA)")
    ap.add_argument("--root", default=str(ledger.ROOT))
    ap.add_argument("--vps-root", default=str(vledger.ROOT))
    args = ap.parse_args(argv)
    root, vps_root = Path(args.root), Path(args.vps_root)
    dry = not args.paper_orders
    if not dry and not (root / APPROVAL).exists():
        print(f"refusing paper orders: {root / APPROVAL} does not exist (David's approval)")
        return 3
    keys = load_keys()
    if keys is None:
        print("no Alpaca paper keys found (.env.alpaca); nothing done")
        return 2
    broker = PaperBroker(keys, dry_run=dry)
    now = datetime.now(UTC)
    if args.command == "scan":
        day = data.scan_day(now)
        r = data.risk_free(day)

        def fetch(sym: str, spot: float, with_gex: bool) -> ChainData | None:
            return data.fetch_chain(broker, sym, now, spot, r, with_gex) if r else None

        out = runner.scan(
            now, broker, root, vps_root=vps_root, fetch=None if args.no_chain else fetch
        )
        print(json.dumps(out, indent=1, default=str))
    elif args.command == "enter":
        print(json.dumps(runner.enter(now, broker, root), indent=1, default=str))
    elif args.command == "manage":
        feats = runner.load_features(broker, now, data.scan_day(now))

        def sma5_of(sym: str, price: float) -> float | None:
            f = feats.get(sym)
            if f is None or len(f) < 4:
                return None
            return (float(f["close"].iloc[-4:].sum()) + price) / 5.0

        out = runner.manage(now, broker, root, sma5_of=sma5_of)
        print(json.dumps(out, indent=1, default=str))
    else:
        day = data.scan_day(now)
        feats = runner.load_features(broker, now, day)
        reg, notes = data.regime(day, feats.get("SPY"))
        market = context.build(now, broker, with_chain=False).market
        text = breport.build(
            now,
            broker,
            reg,
            market,
            runner.last_prices(feats),
            runner.betas_of(feats),
            tpc_root=root,
            vps_root=vps_root,
            scan_day=day.isoformat(),
        )
        print(text + ("Data notes: " + "; ".join(notes) if notes else ""))
    order_calls = [c for c in broker.calls if "/v2/orders" in c[1]]
    print(
        f"order endpoint calls this run: {len(order_calls)} (mode: {'dry run' if dry else 'paper'})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
