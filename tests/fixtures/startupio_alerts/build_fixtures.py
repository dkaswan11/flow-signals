"""Rebuild the alert-email fixtures from the last 3 daily rows of three real exports.

    PYTHONPATH=src python tests/fixtures/startupio_alerts/build_fixtures.py

Only derived alert text is written here (no export is copied). Daily bar open = 09:30 New York
(14:30Z in December); alerts fire at 16:00:05 New York (21:00:05Z).
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from flow_signals.startupio import alerts, load

HERE = Path(__file__).parent
TICKERS = {"NVDA": "NASDAQ", "PLTR": "NASDAQ", "QUBT": "NASDAQ"}
BOILER = (
    "TradingView alert\n\nYour alert {name} was triggered.\n\n{body}\n\n"
    "Manage alerts: https://www.tradingview.com/chart/ \n"
    "You are receiving this email because you set up an alert on TradingView.\n"
)


def last_rows(ticker: str, n: int = 3) -> list[dict[str, str]]:
    path = load.find_stock_file(ticker, "1D")
    with Path(path).open(encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))[1:]
    return [dict(zip(load.COLUMNS, r, strict=True)) for r in rows[-n:]]


def message(mid: str, ind: str, ticker: str, row: dict[str, str], **kw: str) -> dict[str, str]:
    day = row["time"]
    text = alerts.render(
        ind,
        row,
        ticker,
        TICKERS[ticker],
        kw.get("bt", f"{day}T14:30:00Z"),
        kw.get("fired", f"{day}T21:00:05Z"),
        kw.get("tf", "1D"),
    )
    return {
        "id": mid,
        "threadId": f"t-{mid}",
        "date": kw.get("date", f"{day}T21:00:30Z"),
        "from": "TradingView <noreply@tradingview.com>",
        "subject": f"Alert: SUFWD {ind} {ticker}",
        "body": BOILER.format(name=f"SUFWD {ind} {ticker}", body=text),
    }


def write(name: str, msgs: list[dict[str, str]]) -> None:
    (HERE / name).write_text("".join(json.dumps(m) + "\n" for m in msgs), encoding="utf-8")


def main() -> None:
    plain, n = [], 0
    rows = {t: last_rows(t) for t in TICKERS}
    for t, rs in rows.items():
        for r in rs:
            for ind in ("BRAVO", "ECHO"):
                if t == "PLTR" and ind == "ECHO" and r is rs[-1]:
                    continue
                n += 1
                plain.append(message(f"m{n:03d}", ind, t, r))
    write("gmail_20261204T2200.jsonl", plain)
    q = rows["QUBT"][-1]
    wrapped = message("m900", "BRAVO", "QUBT", q, date="2026-12-04T21:05:00Z")
    body = wrapped["body"].replace("|x=", "&#124;x=")
    cut = body.index("|dr=") + 5
    wrapped["body"] = (body[:cut] + "\n" + body[cut:]).replace(
        "Manage alerts", "Q&amp;A &amp; manage alerts"
    )
    conflict = message(
        "m901",
        "BRAVO",
        "NVDA",
        {**rows["NVDA"][-1], "close": "139.99"},
        fired="2026-12-04T21:00:09Z",
    )
    nan = message(
        "m902",
        "ECHO",
        "QUBT",
        {**rows["QUBT"][-2], "flow_value": "", "pos_cross": ""},
        fired="2026-12-03T21:00:30Z",
    )
    bad = message("m903", "ECHO", "NVDA", rows["NVDA"][-1])
    bad["body"] = bad["body"].replace("fv=", 'fv={{plot("Flow Value")}}x')
    hourly = message(
        "m904",
        "BRAVO",
        "NVDA",
        rows["NVDA"][-1],
        tf="60",
        bt="2026-12-04T19:30:00Z",
        fired="2026-12-04T20:30:02Z",
    )
    write("gmail_20261204T2300.jsonl", [wrapped, conflict, nan, bad, hourly, plain[0]])


if __name__ == "__main__":
    main()
