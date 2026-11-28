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
