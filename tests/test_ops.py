import importlib.util
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from flow_signals.ops_health import (
    archive_gaps,
    calendar_problems,
    expected_archive_days,
    ledger_problems,
    status_problems,
)
from flow_signals.paper_vrp import COLUMNS

ROOT = Path(__file__).resolve().parents[1]


def _collector():
    spec = importlib.util.spec_from_file_location(
        "collect_gex_snapshot", ROOT / "scripts" / "collect_gex_snapshot.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["collect_gex_snapshot"] = mod
    spec.loader.exec_module(mod)
    return mod


def _occ_text(symbol: str, n_expiries: int, n_strikes: int) -> str:
    lines = ["header line"]
    for e in range(n_expiries):
        for k in range(n_strikes):
            lines.append(
                "\t".join(
                    [symbol, "x", "2027", "01", f"{e + 1:02d}", str(400 + k), "0", "C P", "10", "5"]
                )
            )
    return "\n".join(lines)


NOW = datetime(2026, 11, 30, 9, 0)


def test_collector_rejects_a_truncated_page(tmp_path, monkeypatch) -> None:
    col = _collector()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(col, "fetch", lambda s: _occ_text(s, 2, 10))  # 40 rows
    out = col.archive_one("SPY", NOW, dry_run=False, force=False)
    assert out["status"] == "FAILED" and "rows" in out["error"]
    assert not (tmp_path / "data/archive/occ/2026-11-30/SPY.parquet").exists()
    assert (tmp_path / "data/raw/gex/occ/2026-11-30/SPY.txt").exists()  # raw kept to debug


def test_collector_archives_once_and_dry_run_writes_nothing(tmp_path, monkeypatch) -> None:
    col = _collector()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(col, "fetch", lambda s: _occ_text(s, 10, 60))  # 1200 rows
    dry = col.archive_one("SPY", NOW, dry_run=True, force=False)
    assert dry["status"].startswith("dry-run ok") and not (tmp_path / "data").exists()
    assert col.archive_one("SPY", NOW, dry_run=False, force=False)["status"] == "archived"
    assert col.archive_one("SPY", NOW, dry_run=False, force=False)["status"] == "already archived"
    frame = pd.read_parquet(tmp_path / "data/archive/occ/2026-11-30/SPY.parquet")
    assert len(frame) == 1200 and "fetched_at" in frame


def test_collector_exits_nonzero_when_any_symbol_fails(tmp_path, monkeypatch) -> None:
    col = _collector()
    monkeypatch.chdir(tmp_path)

    def fetch(symbol: str) -> str:
        if symbol == "QQQ":
            raise TimeoutError("down")
        return _occ_text(symbol, 10, 60)

    monkeypatch.setattr(col, "fetch", fetch)
    assert col.main(["SPY", "QQQ", "--force"]) == 1


def test_expected_days_skip_weekends_holidays_and_todays_run_before_0845() -> None:
    days = expected_archive_days("2026-11-25", datetime(2026, 11, 30, 8, 0))
    assert days == ["2026-11-25", "2026-11-27"]  # 26th Thanksgiving, weekend, 30th not yet due
    assert expected_archive_days("2026-11-25", datetime(2026, 11, 30, 9, 0))[-1] == "2026-11-30"


def test_archive_gaps_name_each_missing_file(tmp_path) -> None:
    (tmp_path / "2026-11-27").mkdir()
    (tmp_path / "2026-11-27" / "SPY.parquet").write_bytes(b"x")
    gaps = archive_gaps(tmp_path, "2026-11-27", datetime(2026, 11, 28, 12, 0))
    assert gaps == ["OCC archive missing 2026-11-27/QQQ"]


def test_status_flags_failed_missing_and_stale_runs() -> None:
    now = datetime(2026, 11, 30, 17, 0)
    ok = {"exit": 0, "finished": "2026-11-30T16:21:00"}
    assert status_problems(ok, "paper_vrp", now) == []
    assert "no status" in status_problems(None, "paper_vrp", now)[0]
    assert "exited 2" in status_problems({**ok, "exit": 2}, "paper_vrp", now)[0]
    assert "4 days" in status_problems({**ok, "finished": "2026-11-20T16:21:00"}, "x", now)[0]


def test_ledger_flags_unsettled_expired_rows_and_bad_columns() -> None:
    row = dict.fromkeys(COLUMNS)
    row.update(entry="2026-11-30", expiry="2026-12-14", legs="[]")
    ledger = pd.DataFrame([row], columns=list(COLUMNS))
    assert ledger_problems(ledger, datetime(2026, 12, 15, 17, 0)) == []
    assert "unsettled" in ledger_problems(ledger, datetime(2026, 12, 21, 17, 0))[0]
    assert "columns" in ledger_problems(ledger.drop(columns="legs"), datetime(2026, 12, 1))[0]


def test_calendar_warns_before_holiday_table_runs_out() -> None:
    assert calendar_problems(datetime(2026, 11, 28)) == []
    assert calendar_problems(datetime(2027, 11, 15))


@pytest.mark.parametrize(
    "name",
    ["run_occ_archive.ps1", "run_paper_vrp.ps1", "run_paper_crypto.ps1", "run_paper_add.ps1"],
)
def test_task_wrappers_go_through_the_pinned_runner(name: str) -> None:
    text = (ROOT / "scripts" / name).read_text(encoding="utf-8")
    assert "ops_run.ps1" in text and "$args" in text
    runner = (ROOT / "scripts" / "ops_run.ps1").read_text(encoding="utf-8")
    assert "PYTHONPATH" in runner and "PREFLIGHT FAILED" in runner


def test_weekly_task_uses_a_longer_staleness_limit() -> None:
    now = datetime(2026, 12, 14, 12, 0)
    status = {"exit": 0, "finished": "2026-12-07T09:00:30", "note": ""}
    assert status_problems(status, "paper_crypto", now) != []  # 7 days > default 4
    assert status_problems(status, "paper_crypto", now, max_age_days=9) == []


def test_crypto_ledger_last_sunday() -> None:
    path = Path(__file__).parents[1] / "scripts" / "paper_crypto_tsmom.py"
    spec = importlib.util.spec_from_file_location("paper_crypto_tsmom", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    from datetime import date

    assert mod.last_sunday(date(2026, 11, 30)) == date(2026, 11, 29)
    assert mod.last_sunday(date(2026, 12, 1)) == date(2026, 11, 29)


def test_daily_add_ledger_goes_stale_after_three_days() -> None:
    status = {"exit": 0, "finished": "2026-12-02T09:15:30", "note": ""}
    assert status_problems(status, "paper_add", datetime(2026, 12, 5, 9, 0), max_age_days=3) == []
    assert status_problems(status, "paper_add", datetime(2026, 12, 6, 9, 0), max_age_days=3)
