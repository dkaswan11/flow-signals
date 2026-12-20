import json

import numpy as np
import pandas as pd
import pytest

from flow_signals.paper_vrp import chain_rows, entry_row, pick_fly, prior_vix_pct, settle, verdict


def _payload(expiries: list[str]) -> dict:
    def epoch(day: str) -> int:
        return int(pd.Timestamp(day, tz="UTC").timestamp())

    calls, puts = [], []
    for e in expiries:
        for k, (cb, ca, pb, pa) in {
            500.0: (12.5, 12.6, 1.5, 1.6),
            510.0: (5.3, 5.4, 4.4, 4.5),
            520.0: (1.3, 1.4, 10.6, 10.8),
        }.items():
            calls.append({"strike": k, "bid": cb, "ask": ca, "expiration": epoch(e)})
            puts.append({"strike": k, "bid": pb, "ask": pa, "expiration": epoch(e)})
    calls.append({"strike": 530.0, "bid": None, "ask": 0.2, "expiration": epoch(expiries[0])})
    return {"optionChain": {"result": [{"options": [{"calls": calls, "puts": puts}]}]}}


def test_yahoo_payload_maps_to_dolt_layout_and_drops_missing_quotes() -> None:
    rows = chain_rows(_payload(["2024-03-22"]))
    assert len(rows) == 6 and set(rows["call_put"]) == {"Call", "Put"}
    assert rows["expiration"].unique().tolist() == ["2024-03-22"]


def test_fly_uses_the_expiry_nearest_two_weeks_not_the_nearest_weekly() -> None:
    chain = chain_rows(_payload(["2024-03-22", "2024-03-25", "2024-03-29", "2024-04-05"]))
    fly = pick_fly("2024-03-15", 509.8, chain)  # 7, 10, 14, 21 days out
    assert fly is not None and fly.expiry == "2024-03-29"


def test_no_expiry_in_range_logs_nothing() -> None:
    chain = chain_rows(_payload(["2024-03-22", "2024-04-12"]))  # 7 and 28 days
    assert pick_fly("2024-03-15", 509.8, chain) is None


def test_vix_percentile_is_from_the_prior_session() -> None:
    days = pd.date_range("2023-01-01", periods=260, freq="D").strftime("%Y-%m-%d")
    vix = pd.Series(np.arange(260, dtype=float), index=days)
    vix.iloc[-1] = -1.0  # entry-day value would rank lowest; it must be ignored
    assert prior_vix_pct(vix, days[-1]) == pytest.approx(1.0)


def test_entry_then_settle_then_verdict() -> None:
    days = pd.date_range("2023-01-01", periods=260, freq="D").strftime("%Y-%m-%d")
    vix = pd.Series(np.linspace(30, 10, 260), index=days)  # falling: prior pct is low -> gate on
    chain = chain_rows(_payload(["2024-03-29"]))
    row = entry_row("2024-03-15", 509.8, chain, vix.rename(lambda d: d))
    assert row is not None and row["gate_vix"]
    assert len(json.loads(row["legs"])) == 4
    ledger = pd.DataFrame([row])
    closes = pd.Series([510.0, 530.0], index=["2024-03-28", "2024-04-01"])  # 03-29 holiday
    out = settle(ledger, closes)
    credit = 5.3 + 4.4 - 1.4 - 1.6
    assert out["pnl_1x"].iloc[0] == pytest.approx(credit * 100 - 4 * 0.65)
    assert pd.isna(ledger["settle"].iloc[0])  # input not mutated
    assert verdict(out)["status"] == "COLLECTING"
    many = pd.concat([out] * 26, ignore_index=True)
    assert verdict(many.assign(pnl_1x=many["pnl_1x"] + np.arange(26)))["status"] == "KEEP"


# --- schedule and run logic (code review 2026-11-28) ---------------------------------
from datetime import datetime  # noqa: E402
from pathlib import Path  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

from flow_signals.paper_vrp import (  # noqa: E402
    COLUMNS,
    due_reason,
    first_session_of_week,
    run_once,
)

NY = ZoneInfo("America/New_York")


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=list(COLUMNS))


def test_first_session_of_week_handles_mondays_and_holiday_mondays() -> None:
    assert first_session_of_week("2026-11-30")  # Monday
    assert not first_session_of_week("2026-12-01")
    assert not first_session_of_week("2027-01-18")  # MLK Monday, closed
    assert first_session_of_week("2027-01-19")  # so Tuesday is the entry day
    assert not first_session_of_week("2026-11-28")  # Saturday


def test_due_only_after_1615_once_and_only_with_todays_bar() -> None:
    ledger = _empty()
    assert (
        due_reason(datetime(2026, 11, 30, 16, 14, tzinfo=NY), ledger, "2026-11-30")
        == "before 16:15 ET"
    )
    assert due_reason(datetime(2026, 11, 30, 16, 20, tzinfo=NY), ledger, "2026-11-30") is None
    stale = due_reason(datetime(2026, 11, 30, 16, 20, tzinfo=NY), ledger, "2026-11-27")
    assert stale is not None and stale.startswith("DUE BUT SKIPPED")
    done = pd.DataFrame([{c: None for c in COLUMNS} | {"entry": "2026-11-30"}])
    assert (
        due_reason(datetime(2026, 11, 30, 18, 0, tzinfo=NY), done, "2026-11-30") == "already logged"
    )


def _vix() -> pd.Series:
    days = pd.date_range("2025-10-01", periods=300, freq="D").strftime("%Y-%m-%d")
    return pd.Series(np.linspace(30, 10, 300), index=days)


def test_run_once_logs_one_entry_then_a_second_run_does_not_duplicate() -> None:
    spy = pd.Series([509.8], index=["2026-11-30"])
    chain = chain_rows(_payload(["2026-12-14"]))
    now = datetime(2026, 11, 30, 16, 20, tzinfo=NY)
    first, notes = run_once(now, _empty(), spy, _vix, lambda: chain)
    assert len(first) == 1 and '"logged": "2026-11-30"' in notes[0]
    second, notes = run_once(now, first, spy, _vix, lambda: chain)
    assert len(second) == 1 and notes[0] == "no entry: already logged"


def test_missing_quotes_are_reported_not_silent() -> None:
    spy = pd.Series([509.8], index=["2026-11-30"])
    zero = chain_rows(_payload(["2026-12-14"])).assign(bid=0.0, ask=0.0)
    out, notes = run_once(
        datetime(2026, 11, 30, 16, 20, tzinfo=NY), _empty(), spy, _vix, lambda: zero
    )
    assert out.empty and notes[0].startswith("DUE BUT SKIPPED: no valid fly")


def test_ledger_csv_round_trip_keeps_gate_bool_and_excludes_gated_off(tmp_path: Path) -> None:
    rows = []
    for i, gate in enumerate([False] + [True] * 26):
        rows.append(
            {c: None for c in COLUMNS}
            | {"entry": f"2026-01-{i + 1:02d}", "gate_vix": gate, "pnl_1x": 100.0 + i}
        )
    rows[0]["pnl_1x"] = -1e6  # a gated-off loser must not count
    path = tmp_path / "ledger.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    back = pd.read_csv(path, dtype={"entry": str, "expiry": str})
    assert back["gate_vix"].dtype == bool
    result = verdict(back)
    assert result["settled_gated_trades"] == 26 and result["status"] == "KEEP"


def test_script_saves_atomically_and_failures_leave_the_ledger_intact(
    tmp_path: Path, monkeypatch
) -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("paper_script", Path("scripts/paper_vrp.py"))
    script = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(script)  # type: ignore[union-attr]
    path = tmp_path / "vrp_ledger.csv"
    script.save_ledger(pd.DataFrame([{"entry": "2026-11-30"}]), path)
    assert path.read_text().startswith("entry") and not list(tmp_path.glob("*.tmp"))

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(pd.DataFrame, "to_csv", boom)
    try:
        script.save_ledger(pd.DataFrame([{"entry": "other"}]), path)
    except OSError:
        pass
    monkeypatch.undo()
    assert "2026-11-30" in path.read_text()  # the old record survives a failed write
