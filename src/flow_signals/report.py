"""JSON, SQLite, and a single static HTML page. No server."""

from __future__ import annotations

import html
import json
import sqlite3
from pathlib import Path
from typing import Any

from flow_signals.contracts import require_report


def write_json(report: dict[str, Any], directory: Path) -> Path:
    require_report(report)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{report['run_id']}.json"
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def write_sqlite(reports: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                strategy TEXT NOT NULL,
                venue TEXT NOT NULL,
                net_pnl REAL NOT NULL,
                sharpe REAL,
                n_trades INTEGER NOT NULL,
                payload TEXT NOT NULL
            )
            """
        )
        conn.execute("DELETE FROM runs")
        for report in reports:
            require_report(report)
            sharpe = report["sharpe"]
            value = None if sharpe is None else sharpe["value"]
            conn.execute(
                "INSERT INTO runs (run_id, strategy, venue, net_pnl, sharpe, n_trades, payload) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    report["run_id"],
                    report["strategy"],
                    report["venue"],
                    report["net_pnl"],
                    value,
                    report["n_trades"],
                    json.dumps(report, sort_keys=True),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.4f}"
    return html.escape(str(value))


def write_html(reports: list[dict[str, Any]], path: Path, *, title: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows: list[str] = []
    for report in reports:
        require_report(report)
        sharpe = report["sharpe"]
        sharpe_txt = "" if sharpe is None else f"{sharpe['value']:.3f}"
        ci = ""
        if sharpe is not None:
            ci = f"[{sharpe['ci_low']:.2f}, {sharpe['ci_high']:.2f}]"
        assumptions = report["assumptions"]
        rows.append(
            "<tr>"
            f"<td>{html.escape(report['strategy'])}</td>"
            f"<td>{html.escape(report['venue'])}</td>"
            f"<td>{html.escape(str(report['data_window'].get('start', '')))}</td>"
            f"<td>{html.escape(str(report['data_window'].get('end', '')))}</td>"
            f"<td>{report['n_trades']}</td>"
            f"<td>{_cell(report['gross_pnl'])}</td>"
            f"<td>{_cell(report['fees'])}</td>"
            f"<td>{_cell(report['slippage_cost'])}</td>"
            f"<td>{_cell(assumptions.get('spread_cost'))}</td>"
            f"<td>{_cell(report['net_pnl'])}</td>"
            f"<td>{sharpe_txt}</td>"
            f"<td>{ci}</td>"
            f"<td>{_cell(report['turnover'])}</td>"
            f"<td>{html.escape(str(assumptions.get('verdict', '')))}</td>"
            "</tr>"
        )
    body = "\n".join(rows)
    document = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{html.escape(title)}</title>
<style>
body {{ font-family: Georgia, serif; margin: 2rem; color: #1c1c1c; }}
table {{ border-collapse: collapse; width: 100%; font-size: 0.9rem; }}
th, td {{ border-bottom: 1px solid #ccc; padding: 0.35rem 0.4rem; text-align: right; }}
th:first-child, td:first-child, td:nth-child(2), td:last-child {{ text-align: left; }}
th {{ font-family: sans-serif; font-size: 0.75rem; letter-spacing: 0.02em; }}
</style>
</head>
<body>
<h1>{html.escape(title)}</h1>
<p>Net P&amp;L is dollars on the fixed notional in each run's assumptions.
Sharpe intervals are circular block bootstrap 95% intervals.</p>
<table>
<thead>
<tr>
<th>Strategy</th><th>Venue</th><th>Start</th><th>End</th><th>Trades</th>
<th>Gross</th><th>Fees</th><th>Slippage</th><th>Spread</th><th>Net</th>
<th>Sharpe</th><th>CI</th><th>Turnover</th><th>Note</th>
</tr>
</thead>
<tbody>
{body}
</tbody>
</table>
</body>
</html>
"""
    path.write_text(document, encoding="utf-8")
