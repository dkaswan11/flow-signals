"""Exit-sweep harness: exits, costs and entries on hand-built bars (preregister_exits)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from flow_signals.preregister_exits import EXITS, N_CONFIGS, N_TRIALS
from flow_signals.studies import exit_sweep as xs

DAY = 86_400_000


def _bars(rows, atr: float = 1.0, start: int = 0) -> xs.Bars:  # noqa: ANN001
    o, h, lo, c = (np.array(x, dtype=float) for x in zip(*rows, strict=True))
    n = len(o)
    ts = start + np.arange(n) * 3_600_000
    keys = pd.to_datetime(ts, unit="ms", utc=True).strftime("%Y-%m-%d").to_numpy()
    return xs.Bars(ts, o, h, lo, c, np.full(n, atr), keys)


def _one(i: int, side: int, end: int) -> xs.Entries:
    return xs.Entries(np.array([i]), np.array([side]), np.array([end]))


NO_COST = {"fee": 0.0, "half_spread": 0.0, "slippage": 0.0}


def test_grid_size_and_trials() -> None:
    assert len(EXITS) == 25 and N_CONFIGS == 475 and N_TRIALS == 580


def test_bracket_long_target_and_stop_first() -> None:
    rows = [(100, 100, 100, 100), (100, 101, 99.5, 100.5), (100.5, 102.5, 100, 102)]
    b = _bars(rows)
    tr = xs.simulate(b, _one(0, 1, 2), ("bracket", 1.0, 2), "taker", NO_COST)
    assert tr[0][2] == pytest.approx(0.02)  # entry 100, target 102 hit on bar 2
    both = _bars([(100, 100, 100, 100), (100, 100.2, 99.9, 100), (100, 103, 98, 100)])
    tr = xs.simulate(both, _one(0, 1, 2), ("bracket", 1.0, 2), "taker", NO_COST)
    assert tr[0][2] == pytest.approx(-0.01)  # stop 99 and target 102 in one bar: stop first


def test_bracket_short_mirror_and_gap_fill() -> None:
    rows = [(100, 100, 100, 100), (100, 100.2, 99.8, 100), (101.5, 101.6, 101.0, 101.2)]
    tr = xs.simulate(_bars(rows), _one(0, -1, 2), ("bracket", 1.0, 1), "taker", NO_COST)
    assert tr[0][2] == pytest.approx(-0.015)  # short stop 101 gapped through: filled at 101.5


def test_no_target_on_entry_bar() -> None:
    rows = [(100, 100, 100, 100), (100, 105, 99.9, 104), (104, 104.5, 103.9, 104)]
    tr = xs.simulate(_bars(rows), _one(0, 1, 2), ("bracket", 1.0, 1), "taker", NO_COST)
    assert tr[0][2] == pytest.approx(0.01)  # target 101 seen on bar 1 only counts from bar 2


def test_trailing_stop_follows_prior_highs() -> None:
    rows = [
        (100, 100, 100, 100),
        (100, 103, 100, 103),
        (103, 105, 102.5, 104),
        (104, 104, 103.4, 103.5),
    ]
    tr = xs.simulate(_bars(rows), _one(0, 1, 3), ("trail", 1.0, 0), "taker", NO_COST)
    assert tr[0][2] == pytest.approx(0.04)  # trail = 105 - 1 = 104 hit on the last bar


def test_time_stop_exits_at_close_after_n_bars() -> None:
    rows = [(100, 100, 100, 100)] + [(100, 100.5, 99.5, 100 + k * 0.1) for k in range(1, 12)]
    tr = xs.simulate(_bars(rows), _one(0, 1, 11), ("time", 8, 0), "taker", NO_COST)
    assert tr[0][2] == pytest.approx(0.008)  # close of bar 8 = 100.8


def test_costs_taker_and_maker_tiers() -> None:
    rows = [(100, 100, 100, 100), (100, 101, 99.5, 100.5), (100.5, 102.5, 100, 102)]
    cost = {"fee": 0.0005, "half_spread": 0.0001, "slippage": 0.0001}
    t = xs.simulate(_bars(rows), _one(0, 1, 2), ("bracket", 1.0, 2), "taker", cost)[0]
    assert t[1] == pytest.approx(0.02 - 0.0007 - 0.0006 * 1.02)  # target exit: no slippage
    m = xs.simulate(_bars(rows), _one(0, 1, 2), ("bracket", 1.0, 2), "maker_in", cost)
    assert m[0][2] == pytest.approx(0.02) and m[0][1] == pytest.approx(
        0.02 - 0.0002 - 0.0002 * 1.02
    )
    up = [(100, 100, 100, 100)] + [(100.5, 101, 100.2, 100.8)] * 4
    assert xs.simulate(_bars(up), _one(0, 1, 4), ("bracket", 1.0, 2), "maker_in", cost) == []


def test_one_position_at_a_time() -> None:
    rows = [(100, 100, 100, 100)] + [(100, 100.3, 99.7, 100)] * 6
    ents = xs.Entries(np.array([0, 2, 5]), np.array([1, 1, 1]), np.array([6, 6, 6]))
    tr = xs.simulate(_bars(rows), ents, ("time", 32, 0), "taker", NO_COST)
    assert len(tr) == 1  # the first trade runs to bar 6; later signals are skipped


def test_tsmom_entries_on_mondays_and_exit_on_off_signal() -> None:
    # Daily bars from Mon 2024-01-01: rising for 6 weeks, then falling.
    start = int(pd.Timestamp("2024-01-01", tz="UTC").value // 10**6)
    n = 70
    closes = np.concatenate([np.linspace(100, 160, 42), np.linspace(160, 90, n - 42)])
    a = {"ts": start + np.arange(n) * DAY, "close": closes}
    e = xs.tsmom_entries(a)
    entry_days = pd.to_datetime(a["ts"][e.signal_bar + 1], unit="ms", utc=True).day_of_week
    assert (entry_days == 0).all()  # every entry is on a Monday
    assert len(e.signal_bar) >= 2
    for i, end in zip(e.signal_bar, e.end, strict=True):
        assert end > i
    # After the decline the 28-day return turns negative: the last trade ends before the data.
    assert e.end[-1] < n - 1


def test_wf_blocks() -> None:
    b = xs.wf_blocks()
    assert b[0] == ("2022-01-01", "2022-06-30") and b[-1] == ("2025-07-01", "2025-10-31")


def test_epoch_ms_handles_any_stored_unit() -> None:
    ts = pd.Series(pd.to_datetime(["2016-01-04 09:30"]).tz_localize("America/New_York"))
    want = 1451917800000
    for unit in ("s", "ms", "us", "ns"):
        assert xs.epoch_ms(ts.dt.as_unit(unit))[0] == want
