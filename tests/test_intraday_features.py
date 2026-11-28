import math

import numpy as np
import pandas as pd
import pytest

from flow_signals.features.flow import (
    session_rolling_sum,
    signed_volume,
    slot_rvol,
    slot_zscore,
    tick_rule_sign,
)
from flow_signals.features.intraday import (
    aggregate,
    atr,
    build_features,
    fractal_structure,
    opening_range,
    prepare_1m,
    prior_day_levels,
    session_vwap,
)
from flow_signals.features.profile import profile_histogram, session_profiles, value_area
from intraday_synth import bars_from_path, business_sessions, random_bars


def _bars(session: str, closes: list[float], opens: list[float] | None = None, **kw):
    c = np.asarray(closes, float)
    o = np.asarray(opens, float) if opens is not None else np.concatenate(([c[0]], c[:-1]))
    return bars_from_path(session, o, c, **kw)


def test_aggregate_builds_5m_bars_from_the_open() -> None:
    closes = [10, 11, 12, 11, 10, 9, 8, 9, 10, 11]
    m1 = prepare_1m(_bars("2018-01-02", closes, volume=np.arange(1, 11, dtype=float)))
    m5 = aggregate(m1, 5)
    assert len(m5) == 2
    first = m5.iloc[0]
    assert first["ts"] == pd.Timestamp("2018-01-02 09:30", tz="America/New_York")
    assert first["close_ts"] == pd.Timestamp("2018-01-02 09:35", tz="America/New_York")
    assert first["open"] == 10 and first["close"] == 10
    assert first["high"] == pytest.approx(12.01) and first["low"] == pytest.approx(9.99)
    assert first["volume"] == 15 and m5.iloc[1]["volume"] == 40


def test_session_vwap_and_weighted_sd_by_hand() -> None:
    m1 = prepare_1m(_bars("2018-01-02", [10, 12], opens=[10, 12], wick=0.0, volume=[1.0, 3.0]))
    vw = session_vwap(m1)
    # Typical prices 10 and 12 with volume 1 and 3: vwap 11.5, var = (100 + 3*144)/4 - 11.5^2.
    assert vw["vwap"].tolist() == pytest.approx([10.0, 11.5])
    assert vw["vwap_sd"].iloc[1] == pytest.approx(math.sqrt(133.0 - 132.25))


def test_vwap_z_and_slope_in_features() -> None:
    closes = list(100 + 0.01 * np.arange(390))
    feats = build_features(_bars("2018-01-02", closes, wick=0.0))
    row = feats.iloc[6]
    assert row["vwap_z"] == pytest.approx((row["close"] - row["vwap"]) / row["vwap_sd"])
    assert np.isnan(feats["vwap_slope"].iloc[5]) and feats["vwap_slope"].iloc[6] == 1.0


def test_opening_range_is_hidden_until_the_range_closes() -> None:
    closes = [100.0] * 390
    closes[10], closes[20], closes[40] = 101.0, 99.0, 105.0
    m1 = prepare_1m(_bars("2018-01-02", closes, opens=closes, wick=0.0))
    orb = opening_range(m1, 30).iloc[0]
    assert (orb["orb_high"], orb["orb_low"], orb["orb_mid"]) == (101.0, 99.0, 100.0)
    feats = build_features(m1.drop(columns="mod"))
    assert feats["orb_high"].iloc[:5].isna().all() and feats["orb_high"].iloc[5] == 101.0
    assert build_features(m1.drop(columns="mod"), orb_minutes=15)["orb_high"].iloc[2] == 101.0


def test_prior_day_levels_come_from_the_previous_session() -> None:
    day1 = _bars("2018-01-02", [100, 103, 98, 101], wick=0.0)
    day2 = _bars("2018-01-03", [101, 102], wick=0.0)
    levels = prior_day_levels(prepare_1m(pd.concat([day1, day2], ignore_index=True)))
    assert levels["pdh"].isna().iloc[0]
    assert levels.iloc[1][["pdh", "pdl", "pdc"]].tolist() == [103.0, 98.0, 101.0]


def test_volume_profile_spreads_volume_and_grows_the_value_area() -> None:
    levels, hist = profile_histogram(
        np.array([100.10, 100.05]), np.array([100.00, 100.05]), np.array([300.0, 200.0])
    )
    assert levels.tolist() == pytest.approx([100.00, 100.05, 100.10])
    assert hist.tolist() == pytest.approx([100.0, 300.0, 100.0])
    # 70% of 500 = 350: POC 300, then the tie goes up -> 400.
    assert value_area(levels, hist) == pytest.approx((100.05, 100.10, 100.05))
    lv = np.array([1.0, 2.0, 3.0, 4.0])
    assert value_area(lv, np.array([30.0, 50.0, 10.0, 10.0])) == (2.0, 2.0, 1.0)


def test_session_profile_per_session() -> None:
    day = _bars("2018-01-02", [100.0, 100.0], opens=[100.0, 100.0], wick=0.0)
    prof = session_profiles(day).iloc[0]
    assert prof["poc"] == pytest.approx(100.0) and prof["vah"] == pytest.approx(100.0)


def test_slot_rvol_uses_only_prior_sessions_of_the_same_slot() -> None:
    vol = pd.Series([10.0, 1.0, 20.0, 2.0, 60.0, 9.0])
    slot = pd.Series([0, 1, 0, 1, 0, 1])
    rv = slot_rvol(vol, slot, 2)
    assert rv.iloc[:4].isna().all()
    assert rv.iloc[4] == pytest.approx(60.0 / 15.0) and rv.iloc[5] == pytest.approx(9.0 / 1.5)


def test_tick_rule_carries_zero_ticks_and_resets_each_session() -> None:
    day1 = _bars("2018-01-02", [10.0, 10.1, 10.1, 10.0], opens=[9.9, 10.0, 10.1, 10.1])
    day2 = _bars("2018-01-03", [10.0, 10.0], opens=[10.2, 10.0])
    m1 = prepare_1m(pd.concat([day1, day2], ignore_index=True))
    assert tick_rule_sign(m1).tolist() == [1.0, 1.0, 1.0, -1.0, -1.0, -1.0]
    sv = signed_volume(m1)
    assert session_rolling_sum(sv, m1["session"], 2).tolist()[1:4] == [2000.0, 2000.0, 0.0]


def test_slot_zscore_by_hand() -> None:
    x = pd.Series([1.0, 3.0, 5.0])
    z = slot_zscore(x, pd.Series([0, 0, 0]), 2)
    # Prior two: mean 2, sample std sqrt(2).
    assert np.isnan(z.iloc[1]) and z.iloc[2] == pytest.approx(3.0 / math.sqrt(2.0))


def test_fractal_structure_up_down_and_range() -> None:
    hi = np.array([1, 3, 2, 4, 3, 5, 4], float)
    lo = np.array([1, 0.5, 1, 2, 1.5, 3, 2.5], float)
    # Highs pivot at 1 (3) and 3 (4), confirmed at 2 and 4; lows pivot at 1 (0.5), 4 (1.5).
    out = fractal_structure(hi, lo)
    assert out[:5] == ["range"] * 5 and out[5] == "up"
    assert fractal_structure(-lo, -hi)[5] == "down"


def test_atr_simple_mean_of_true_ranges_within_session() -> None:
    bars = pd.DataFrame(
        {
            "session": ["a", "a", "a", "b"],
            "high": [10.0, 12.0, 11.0, 20.0],
            "low": [9.0, 10.5, 10.0, 19.0],
            "close": [9.5, 11.0, 10.5, 19.5],
        }
    )
    # TRs: 1, max(1.5, 2.5, 1.0) = 2.5, 1, 1 (new session: high-low only).
    assert atr(bars, periods=2).tolist()[1:] == pytest.approx([1.75, 1.75, 1.0])


def test_features_are_point_in_time_when_future_bars_are_appended() -> None:
    sessions = business_sessions("2018-01-02", 25)
    bars = random_bars(sessions, seed=3, half_days=frozenset({sessions[7]}))
    cut = pd.Timestamp(f"{sessions[22]} 11:00", tz="America/New_York")
    past = bars[bars["ts"] < cut]
    full = build_features(bars, bars.assign(close=bars["close"] * 0.2))
    part = build_features(past, past.assign(close=past["close"] * 0.2))
    head = full[full["close_ts"] <= cut].reset_index(drop=True)
    pd.testing.assert_frame_equal(head, part, check_dtype=False)
    assert head["rvol"].notna().any() and head["cvd30_z"].notna().any()


def test_missing_vixy_is_recorded_as_not_met() -> None:
    feats = build_features(random_bars(business_sessions("2018-01-02", 2)))
    assert not feats["has_vixy"].any() and feats["vixy_ret"].isna().all()
