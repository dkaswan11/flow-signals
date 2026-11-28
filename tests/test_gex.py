import math
from datetime import datetime, time, timedelta

from flow_signals.gex import NY, ChainRow, gamma_profile, levels, per_strike_table

NOW = datetime(2026, 11, 2, 10, 0, tzinfo=NY)
EXP = (NOW.date() + timedelta(days=30)).isoformat()
R, Q = 0.04, 0.012


def _hand_gex(spot: float, strike: float, iv: float, oi: float, sign: float) -> float:
    settle = datetime.combine(NOW.date() + timedelta(days=30), time(16, 0), tzinfo=NY)
    t = (settle - NOW).total_seconds() / (365.25 * 24 * 3600)
    vs = iv * math.sqrt(t)
    d1 = (math.log(spot / strike) + (R - Q + 0.5 * iv * iv) * t) / vs
    g = math.exp(-Q * t) * math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi) / (spot * vs)
    return sign * g * oi * 100 * spot * spot * 0.01


def _row(strike: float, right: str, oi: float = 1000.0, iv: float = 0.15) -> ChainRow:
    return ChainRow(EXP, strike, right, oi, iv, "2026-10-30")  # type: ignore[arg-type]


def test_single_atm_call_matches_the_hand_value_and_the_put_is_its_negative() -> None:
    call = levels([_row(700, "C")], 700.0, NOW, R, Q)
    put = levels([_row(700, "P")], 700.0, NOW, R, Q)
    expected = _hand_gex(700, 700, 0.15, 1000, +1)
    assert expected > 0
    assert abs(call.net_gex_usd_per_1pct - expected) < 1e-6 * abs(expected)
    assert abs(put.net_gex_usd_per_1pct + expected) < 1e-6 * abs(expected)
    assert call.regime == "pos" and put.regime == "neg"


def test_flip_lies_between_a_put_block_below_and_a_call_block_above() -> None:
    rows = [_row(690, "P", oi=5000), _row(710, "C", oi=5000)]
    lv = levels(rows, 700.0, NOW, R, Q)
    assert lv.flip_profile is not None and 690 < lv.flip_profile < 710
    assert lv.flip_cumstrike is not None and 690 <= lv.flip_cumstrike <= 710


def test_walls_pick_the_largest_dollar_gamma_strikes_near_spot() -> None:
    rows = [
        _row(705, "C", oi=1000),
        _row(715, "C", oi=9000),
        _row(800, "C", oi=90000),
        _row(695, "P", oi=8000),
        _row(690, "P", oi=1000),
    ]
    lv = levels(rows, 700.0, NOW, R, Q)
    assert lv.call_wall == 715  # 800 is outside the +/-5% band
    assert lv.put_wall == 695
    assert lv.call_wall_raw_oi == 715


def test_inverted_sign_flips_every_gamma_output() -> None:
    rows = [_row(690, "P", oi=3000), _row(705, "C", oi=2000), _row(712, "C", oi=4000)]
    std = per_strike_table(rows, 700.0, NOW, R, Q)
    inv = per_strike_table(rows, 700.0, NOW, R, Q, sign="inverted")
    assert (std["net_gex"] == -inv["net_gex"]).all()
    p_std = gamma_profile(rows, 700.0, NOW, R, Q)
    p_inv = gamma_profile(rows, 700.0, NOW, R, Q, sign="inverted")
    assert (p_std["net_gex"] == -p_inv["net_gex"]).all()
    a = levels(rows, 700.0, NOW, R, Q)
    b = levels(rows, 700.0, NOW, R, Q, sign="inverted")
    assert a.net_gex_usd_per_1pct == -b.net_gex_usd_per_1pct
    assert a.flip_profile == b.flip_profile  # same zero, opposite sides


def test_expired_far_dated_and_empty_contracts_are_dropped_and_counted() -> None:
    old = ChainRow((NOW.date() - timedelta(days=1)).isoformat(), 700, "C", 100, 0.2, "x")
    far = ChainRow((NOW.date() + timedelta(days=200)).isoformat(), 700, "C", 100, 0.2, "x")
    no_oi = _row(700, "C", oi=0)
    lv = levels([old, far, no_oi, _row(700, "C")], 700.0, NOW, R, Q)
    assert lv.n_contracts == 1 and lv.n_dropped == 3


def test_same_day_expiry_counts_toward_zero_dte_share() -> None:
    today = ChainRow(NOW.date().isoformat(), 700, "C", 1000, 0.15, "x")
    lv = levels([today, _row(700, "C")], 700.0, NOW, R, Q)
    assert 0.5 < lv.zero_dte_share < 1.0  # 0DTE ATM gamma is larger than 30-day gamma
