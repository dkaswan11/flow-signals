"""Command line. `python -m flow_signals backtest` writes reports/."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Never

from flow_signals.report import write_html, write_json, write_sqlite
from flow_signals.studies import run_all


def _backtest(out: Path) -> int:
    reports = run_all()
    for report in reports:
        write_json(report, out)
        sharpe = report["sharpe"]
        sharpe_txt = "n/a" if sharpe is None else f"{sharpe['value']:.3f}"
        print(
            f"{report['run_id']} trades={report['n_trades']} "
            f"net={report['net_pnl']:.2f} sharpe={sharpe_txt} "
            f"ic={report['assumptions'].get('information_coefficient')}"
        )
    write_sqlite(reports, out / "runs.sqlite")
    write_html(reports, out / "index.html", title="Flow signals")
    print(f"wrote {len(reports)} runs to {out}")
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="flow_signals")
    sub = parser.add_subparsers(dest="cmd", required=True)
    backtest = sub.add_parser("backtest", help="run registered studies and write reports")
    backtest.add_argument("--out", default="reports", type=Path)
    args = parser.parse_args(argv)
    if args.cmd == "backtest":
        raise SystemExit(_backtest(args.out))
    _unexpected: Never = args.cmd
    raise AssertionError(_unexpected)
