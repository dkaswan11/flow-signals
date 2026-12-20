"""ADD improvement round: engine pieces on hand-built bars (preregister_add_variants)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from flow_signals.preregister_add import COSTS
from flow_signals.preregister_add_variants import N_TRIALS, VARIANTS
from flow_signals.studies import add_variant_engine as eng
from flow_signals.studies import adr_trades as at
from flow_signals.studies.add_variants import wf_blocks as blocks

T0 = int(pd.Timestamp("2024-01-10 09:00", tz="UTC").value // 10**6)


def test_eight_variants_104_trials() -> None:
    assert len(VARIANTS) == 8 and N_TRIALS == 104


def test_walk_forward_blocks_cover_2022_to_holdout() -> None:
    b = blocks()
    assert b[0] == ("2022-01-01", "2022-06-30") and b[-1] == ("2025-07-01", "2025-10-31")
    assert len(b) == 8


def test_aggregate_bars_sums_delta_and_aligns_to_utc() -> None:
    ts = T0 + 60_000 * np.array([0, 1, 2, 3, 4, 5, 7])
    o = np.arange(7.0)
    h, lo, c = o + 2, o - 1, o + 0.5
    v, d = np.ones(7), np.array([1.0, -2, 3, 1, 1, 5, -1])
    a = eng.aggregate_bars(ts, o, h, lo, c, v, d, 5)
    assert a["ts"].tolist() == [T0, T0 + 300_000]
    assert a["open"].tolist() == [0.0, 5.0] and a["close"].tolist() == [4.5, 6.5]
    assert a["high"].tolist() == [6.0, 8.0] and a["low"].tolist() == [-1.0, 4.0]
    assert a["delta"].tolist() == [4.0, 4.0] and a["volume"].tolist() == [5.0, 2.0]


def test_widen_stops_long_and_short() -> None:
    sig = np.array([1, 0, -1], dtype=np.int8)
    close = np.array([100.0, 100.0, 100.0])
    stop = np.array([99.9, np.nan, 100.1])  # 10 bp: closer than the 56 bp floor
    tgt = np.array([100.2, np.nan, 99.8])
    s, t = eng.widen_stops(sig, close, stop, tgt, 0.0056, 2.0)
    assert s[0] == pytest.approx(99.44) and t[0] == pytest.approx(101.12)
    assert s[2] == pytest.approx(100.56) and t[2] == pytest.approx(98.88)
    far = eng.widen_stops(sig, close, np.array([99.0, np.nan, 101.0]), tgt, 0.0056, 2.0)
    assert far[0][0] == 99.0 and far[1][0] == 100.2  # already wide enough: unchanged


def _bars(rows):  # noqa: ANN001, ANN202
    o, h, lo, c = (np.array(x, dtype=float) for x in zip(*rows, strict=True))
    n = len(o)
    ts = T0 + 60_000 * np.arange(n)
    return at.Bars(ts, o, h, lo, c, np.zeros(n, dtype=int), np.ones(n, dtype=bool))


MAKER = 0.0002


def test_maker_no_fill_on_touch_then_fill_on_trade_through_and_target() -> None:
    rows = [
        (100, 100.2, 99.9, 100.0),  # 0 signal, limit 100
        (100.1, 100.3, 100.0, 100.2),  # 1 touches 100: no fill
        (100.1, 100.2, 99.95, 100.1),  # 2 trades through: fill at 100
        (100.1, 101.0, 100.05, 100.9),  # 3 high 101.0 == target: no fill (strict)
        (100.9, 101.2, 100.8, 101.1),  # 4 through the target
    ]
    sig = np.array([1, 0, 0, 0, 0], dtype=np.int8)
    tgt, stp = np.full(5, 101.0), np.full(5, 99.5)
    tr = eng.simulate_maker(_bars(rows), sig, tgt, stp, COSTS["lowcost"], MAKER, 5)
    assert len(tr) == 1
    t = tr[0]
    assert t["entry_px"] == 100.0 and t["entry_ts"] == T0 + 2 * 60_000
    assert t["reason"] == "target" and t["exit_px"] == 101.0
    assert t["net_ret"] == pytest.approx(0.01 - MAKER - MAKER * 1.01)


def test_maker_unfilled_and_fill_bar_stop() -> None:
    up = [(100, 100.2, 99.9, 100.0)] + [(100.1, 100.5, 100.0, 100.4)] * 6
    sig = np.zeros(7, dtype=np.int8)
    sig[0] = 1
    assert (
        eng.simulate_maker(
            _bars(up), sig, np.full(7, 101.0), np.full(7, 99.5), COSTS["lowcost"], MAKER, 5
        )
        == []
    )
    crash = [(100, 100.2, 99.9, 100.0), (99.9, 99.95, 99.3, 99.4), (99.4, 99.5, 99.2, 99.3)]
    sig = np.array([1, 0, 0], dtype=np.int8)
    tr = eng.simulate_maker(
        _bars(crash), sig, np.full(3, 101.0), np.full(3, 99.5), COSTS["lowcost"], MAKER, 5
    )
    t = tr[0]
    assert t["reason"] == "stop" and t["exit_px"] == 99.5 and t["exit_bar"] == 1
    taker = at.side_cost(COSTS["lowcost"], 1.0, True)
    assert t["net_ret"] == pytest.approx(-0.005 - MAKER - taker * 0.995)


def test_prior_day_levels_breakout_and_balance() -> None:
    day = 86_400_000
    ts = np.array([0, 1, 2, 3]) * day
    o = np.array([10.0, 11.0, 13.0, 12.0])
    h = np.array([12.0, 14.0, 15.0, 16.0])
    lo = np.array([9.0, 10.0, 12.0, 11.0])
    c = np.array([11.0, 13.0, 14.5, 12.5])
    ctx = eng.prior_day_levels(eng.daily_table(ts, o, h, lo, c))
    assert ctx.loc[2, "pdl"] == 10.0 and ctx.loc[2, "pdh"] == 14.0
    assert bool(ctx.loc[2, "brk_up"]) is True  # day 1 close 13 > day 0 high 12
    assert bool(ctx.loc[3, "brk_up"]) is True and bool(ctx.loc[3, "brk_dn"]) is False
    assert bool(ctx.loc[3, "balance"]) is True  # opens 12 inside day 2's 12..15
    assert bool(ctx.loc[2, "balance"]) is True and bool(ctx.loc[1, "balance"]) is True


def test_funding_gate_uses_only_settled_rates() -> None:
    t = np.arange(1, 8) * 1000
    r = np.array([1.0, 2, 3, 4, 5, 6, 0])
    last, med = eng.funding_median_gate(np.array([3500, 7000, 7001]), t, r, 3)
    assert last[0] == 3.0 and np.isnan(med[0])  # only 2 earlier settlements
    assert last[1] == 6.0 and med[1] == 4.0  # 7000 itself not yet settled
    assert last[2] == 0.0 and med[2] == 5.0


def test_keep_labels() -> None:
    sig = np.array([1, -1, 1, -1, 0], dtype=np.int8)
    out = eng.keep_labels(
        sig, np.array([True, True, False, False, True]), np.array([False, True, False, False, True])
    )
    assert out.tolist() == [1, -1, 0, 0, 0]
