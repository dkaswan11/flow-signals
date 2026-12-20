"""Close-confirmed S/R and weekly trend filter: hand-built inputs (preregister_srhtf)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from flow_signals.features import srhtf
from flow_signals.preregister_srhtf import N_TRIALS


def test_trial_count() -> None:
    assert N_TRIALS == 96


def test_trend_uses_only_completed_weeks() -> None:
    closes = np.array([10.0] * 10 + [20.0, 5.0, 5.0])
    s = srhtf.trend_from_weekly(closes, weeks=10)
    assert np.isnan(s[:10]).all()  # week 9 is the first with a 10-week SMA; known at week 10
    assert s[10] == 0.0  # close[9] == SMA -> flat
    assert s[11] == 1.0  # close[10]=20 > mean(10*9, 20)=11
    assert s[12] == -1.0  # close[11]=5 < SMA
    # Changing a later week never changes an earlier sign.
    later = closes.copy()
    later[12] = 1000.0
    assert np.array_equal(srhtf.trend_from_weekly(later, 10)[:13], s[:13], equal_nan=True)


def _spy_bars(sessions: list[str], closes: list[float], lows: list[float]) -> pd.DataFrame:
    rows = []
    for s, c, lo in zip(sessions, closes, lows, strict=True):
        ts = pd.Timestamp(f"{s} 09:30", tz="America/New_York")
        rows.append({"ts": ts, "session": s, "open": c, "high": c + 1, "low": lo, "close": c})
    return pd.DataFrame(rows)


def test_spy_week_table_prior_week_low_and_trend() -> None:
    # 12 Mondays, one session a week; week 11 closes far above its SMA.
    mondays = pd.date_range("2024-01-01", periods=12, freq="W-MON").strftime("%Y-%m-%d").tolist()
    closes = [100.0] * 10 + [130.0, 90.0]
    lows = [99.0 - k for k in range(12)]
    table = srhtf.spy_week_table(_spy_bars(mondays, closes, lows)).set_index("session")
    assert math.isnan(table.loc[mondays[0], "pwl"])
    assert table.loc[mondays[5], "pwl"] == lows[4]
    assert pd.isna(table.loc[mondays[9], "htf"])  # only 9 completed weeks before it
    assert table.loc[mondays[10], "htf"] == "flat"
    assert table.loc[mondays[11], "htf"] == "up"  # from week 10's 130, not its own 90


def test_sr_close_confirm_wick_vs_breach() -> None:
    base = {"atr5": 1.0, "pdl": 100.0, "prior_val": math.nan}
    assert srhtf.sr_close_confirm({**base, "low": 99.5, "close": 100.2})  # wick through, held
    assert srhtf.sr_close_confirm({**base, "low": 100.2, "close": 100.9})  # inside the buffer
    assert not srhtf.sr_close_confirm({**base, "low": 99.5, "close": 99.9})  # closed below
    assert not srhtf.sr_close_confirm({**base, "low": 100.3, "close": 101.0})  # never tested
    assert not srhtf.sr_close_confirm({**base, "low": 99.5, "close": 100.2, "atr5": math.nan})
    assert srhtf.sr_close_confirm({"atr5": 1.0, "pwl": 50.0, "low": 49.0, "close": 50.0})


def test_crypto_week_ids_start_on_monday_utc() -> None:
    sun = int(pd.Timestamp("2024-01-07 23:59", tz="UTC").value // 10**6)
    mon = int(pd.Timestamp("2024-01-08 00:00", tz="UTC").value // 10**6)
    w = srhtf.week_id(np.array([sun, mon]))
    assert w[1] == w[0] + 1


def test_crypto_trend_at_and_filter() -> None:
    start = int(pd.Timestamp("2024-01-01", tz="UTC").value // 10**6)  # a Monday
    ts = start + np.arange(13 * 7) * 86_400_000  # one bar a day for 13 weeks
    close = np.repeat([10.0] * 10 + [20.0, 5.0, 5.0], 7)
    weeks, signs = srhtf.crypto_week_trend(ts, close)
    tr = srhtf.trend_at(ts, weeks, signs)
    assert np.isnan(tr[: 10 * 7]).all()
    assert (tr[11 * 7 : 12 * 7] == 1.0).all() and (tr[12 * 7 :] == -1.0).all()
    sig = np.zeros(len(ts), dtype=np.int8)
    sig[[11 * 7, 11 * 7 + 1, 12 * 7, 12 * 7 + 1, 3]] = [1, -1, 1, -1, 1]
    kept = srhtf.filter_labels(sig, tr)
    assert np.flatnonzero(kept).tolist() == [11 * 7, 12 * 7 + 1]


def _mr_row(**kw):  # noqa: ANN003, ANN202
    items = {
        "vwap_stretch": True,
        "near_support": True,
        "low_rvol": True,
        "cvd15_not_negative": True,
        "structure_not_down": False,
        "vixy_easing": False,
    }
    return {"mr_score": 4, "mr_items": items, "tr_score": 0, "tr_items": {}, **kw}


def test_spy_playbooks_filter_and_swap() -> None:
    from flow_signals.studies import srhtf as study

    row = _mr_row(htf="up", sr_ok=False)
    assert study.htf_playbook("mr", 4).entry(row, None)[0]
    assert not study.htf_playbook("mr", 4).entry({**row, "htf": "down"}, None)[0]
    assert not study.htf_playbook("mr", 4).entry({**row, "htf": float("nan")}, None)[0]
    # near_support counted 1 of the 4; swapping in a failed close-confirm drops it to 3.
    ok, score, items = study.mr_sr_playbook(4).entry(row, None)
    assert (ok, score) == (False, 3) and "near_support" not in items
    assert study.mr_sr_playbook(4).entry({**row, "sr_ok": True}, None)[:2] == (True, 4)
    assert study.sr_bounce_playbook().entry({"sr_ok": True}, None)[0]
    assert study.htf_playbook("tr", 5).exits == "tr"
