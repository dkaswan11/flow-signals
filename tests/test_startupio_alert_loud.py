"""Exit 3 (LOUD) only for tickers whose TradingView alerts are configured: their missing or
partial sessions, and any reject. The other tickers' empty sessions are listed, not loud."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from flow_signals import preregister_startupio_r2 as R
from test_startupio_alerts import HEADER, ING, export_row
from test_startupio_alerts_bravo2 import DEC9, fx

DEC7_TO_9 = (
    "d7-bravo-old",
    "d7-echo",
    *(f"d{d}-{i}" for d in (8, 9) for i in ("bravo", "bravo2", "echo")),
)


def universe(tmp: Path) -> Path:
    d = tmp / "stocks"
    d.mkdir()
    days = ("2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04")
    for t in R.STOCKS:
        rows = [",".join(export_row(x, 100.0 + i)) for i, x in enumerate(days)]
        (d / f"BATS_{t}, 1D.csv").write_text(HEADER + "\n" + "\n".join(rows) + "\n", "utf-8")
    (d / "READY.txt").write_text("ok", encoding="utf-8")
    return d


def ingest(tmp: Path, msgs: list[dict]) -> tuple[int, dict]:
    inbox = tmp / "inbox"
    inbox.mkdir()
    (inbox / "gmail_20261210T1037.jsonl").write_text(
        "".join(json.dumps(m) + "\n" for m in msgs), encoding="utf-8"
    )
    args = ["--inbox", str(inbox), "--out", str(tmp / "out"), "--drop", str(tmp / "drop")]
    code = ING.main([*args, "--stocks", str(universe(tmp)), "--now", DEC9.isoformat()])
    return code, json.loads((tmp / "out" / "status.json").read_text())


def test_configured_tickers_are_nvda_and_in_the_universe() -> None:
    assert ING.CONFIGURED == ("NVDA",) and set(ING.CONFIGURED) <= set(R.STOCKS)


def test_the_real_shape_nvda_complete_and_23_silent_tickers_exits_0(tmp_path: Path) -> None:
    code, status = ingest(tmp_path, fx(*DEC7_TO_9))
    assert code == 0 and status["configured"] == ["NVDA"]
    assert status["missing"] == [] and status["partial"] == [] and status["rejects"] == 0
    assert len(status["not_configured_missing"]) == 23 * 3
    assert "PLTR 2026-12-07" in status["not_configured_missing"]
    rows = list(csv.DictReader((tmp_path / "out" / "bars.csv").open(encoding="utf-8")))
    assert len(rows) == 24 * 3 and sum(r["status"] == "missing" for r in rows) == 69
    assert status["newest_merged_bar"]["NVDA"] == "2026-12-09"


def test_a_missing_nvda_session_still_exits_3(tmp_path: Path) -> None:
    code, status = ingest(tmp_path, fx(*DEC7_TO_9[:5]))
    assert code == 3 and status["missing"] == ["NVDA 2026-12-09"]


def test_a_partial_nvda_session_still_exits_3(tmp_path: Path) -> None:
    code, status = ingest(tmp_path, fx(*(i for i in DEC7_TO_9 if i != "d9-bravo2")))
    assert code == 3 and status["partial"] == ["NVDA 2026-12-09"]


def test_a_reject_still_exits_3(tmp_path: Path) -> None:
    bad = fx("d9-echo")[0]
    bad = {**bad, "id": "bad", "body": bad["body"].replace("pc=0", "pc={{plot_1}}")}
    code, status = ingest(tmp_path, [*fx(*DEC7_TO_9), bad])
    assert code == 3 and status["rejects"] == 1 and status["missing"] == []


def test_an_unconfigured_ticker_with_no_emails_is_not_loud(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    stocks = universe(tmp_path)
    out, drop = tmp_path / "out", tmp_path / "drop"
    assert ING.run(inbox, out, drop, stocks, DEC9, ("PLTR", "QUBT"), ()) == 0
    status = json.loads((out / "status.json").read_text())
    assert status["missing"] == [] and len(status["not_configured_missing"]) == 6
    assert ING.run(inbox, out, drop, stocks, DEC9, ("PLTR", "QUBT")) == 3
