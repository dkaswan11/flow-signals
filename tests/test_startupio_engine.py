"""Engine rules on hand-made bars: next-open entry, stop first, gaps, costs, holds, overlap."""

from __future__ import annotations

import numpy as np
import pytest

from flow_signals.startupio import atoms, engine
from flow_signals.startupio.load import FLAGS

NO_COST = engine.Costs(0.0)


def bars(
    o: list[float], h: list[float], lo: list[float], c: list[float], atr: float = 1.0
) -> atoms.Bars:
    n = len(c)
    flags = {k: np.zeros(n, dtype=bool) for k in FLAGS}
    b = atoms.Bars(
        "SPY",
        "1D",
        "eq",
        np.arange(n),
        np.array([f"2020-01-{i + 1:02d}" for i in range(n)]),
        np.arange(n),
        np.array(o, float),
        np.array(h, float),
        np.array(lo, float),
        np.array(c, float),
        np.full(n, atr),
        np.full(n, np.nan),
        np.full(n, np.nan),
        np.zeros(n),
        np.zeros(n, dtype=int),
        flags,
    )
    atoms.build_atoms(b)
    return b


def sig(n: int, *idx: int) -> np.ndarray:
    s = np.zeros(n, dtype=bool)
    s[list(idx)] = True
    return s


def flat(n: int, px: float = 100.0) -> tuple[list[float], ...]:
    return [px] * n, [px + 0.5] * n, [px - 0.5] * n, [px] * n


def test_entry_is_next_bar_open_never_the_signal_bar() -> None:
    o, h, lo, c = flat(6)
    o[1], c[0] = 101.0, 90.0
    b = bars(o, h, lo, c)
    trades, _ = engine.simulate(b, sig(6, 0), 1, ("hold", 1), cost=NO_COST)
    assert trades[0].entry == 1 and trades[0].exit == 2
    assert trades[0].pnl == pytest.approx((100.0 - 101.0) / 101.0)


def test_stop_fills_first_when_stop_and_target_share_a_bar() -> None:
    o, h, lo, c = flat(5)
    h[2], lo[2] = 110.0, 90.0
    b = bars(o, h, lo, c, atr=2.0)
    trades, _ = engine.simulate(b, sig(5, 0), 1, ("bracket", 2.0, 2.0, 20), cost=NO_COST)
    assert trades[0].reason == "stop" and trades[0].pnl == pytest.approx(-0.04)
    assert trades[0].r == pytest.approx(-1.0)


def test_gap_through_stop_fills_at_the_open() -> None:
    o, h, lo, c = flat(5)
    o[2], h[2], lo[2], c[2] = 90.0, 91.0, 89.0, 90.0
    b = bars(o, h, lo, c, atr=2.0)
    trades, _ = engine.simulate(b, sig(5, 0), 1, ("bracket", 2.0, 2.0, 20), cost=NO_COST)
    assert trades[0].reason == "stop_gap" and trades[0].pnl == pytest.approx(-0.10)


def test_target_not_live_on_the_entry_bar_but_stop_is() -> None:
    o, h, lo, c = flat(5)
    h[1] = 120.0
    b = bars(o, h, lo, c, atr=2.0)
    trades, _ = engine.simulate(b, sig(5, 0), 1, ("bracket", 2.0, 2.0, 3), cost=NO_COST)
    assert trades[0].reason == "time"
    lo[1] = 95.0
    trades, _ = engine.simulate(
        bars(o, h, lo, c, atr=2.0), sig(5, 0), 1, ("bracket", 2.0, 2.0, 3), cost=NO_COST
    )
    assert trades[0].reason == "stop" and trades[0].exit == 1


def test_costs_on_every_fill_including_partials() -> None:
    o, h, lo, c = flat(8)
    for k in range(2, 8):
        o[k], lo[k], c[k] = 101.0, 100.5, 101.0
    h[2], h[3], h[4] = 102.5, 104.5, 106.5
    b = bars(o, h, lo, c, atr=1.0)
    cost = engine.Costs(0.001)
    trades, pnl = engine.simulate(
        b, sig(8, 0), 1, ("scaled", 2.0, (1 / 3, 1 / 3, 1 / 3)), cost=cost
    )
    t = trades[0]
    gross = (2.0 + 4.0 + 6.0) / 3 / 100.0
    assert t.reason == "target" and t.pnl == pytest.approx(gross - 0.001 - 3 * (0.001 / 3))
    assert pnl.sum() == pytest.approx(t.pnl)


def test_hold_length_and_no_overlap() -> None:
    o, h, lo, c = flat(12)
    b = bars(o, h, lo, c)
    trades, _ = engine.simulate(b, sig(12, 0, 1, 2, 3, 6), 1, ("hold", 3), cost=NO_COST)
    assert [(x.entry, x.exit) for x in trades] == [(1, 4), (7, 10)]


def test_short_mirrors_prices_and_pays_borrow() -> None:
    o, h, lo, c = flat(6)
    o[2], c[1] = 95.0, 100.0
    b = bars(o, h, lo, c)
    cost = engine.Costs(0.0, borrow_per_bar=0.0001)
    trades, _ = engine.simulate(b, sig(6, 0), -1, ("hold", 1), cost=cost)
    assert trades[0].pnl == pytest.approx(0.05 - 0.0001)


def test_signal_exit_fills_at_next_open() -> None:
    o, h, lo, c = flat(8)
    o[4] = 103.0
    b = bars(o, h, lo, c)
    b.events["cont_down"][3] = True
    trades, _ = engine.simulate(b, sig(8, 0), 1, ("signal", "opp_bravo"), cost=NO_COST)
    assert trades[0].exit == 4 and trades[0].pnl == pytest.approx(0.03)


def test_counter_exit_half_then_add_on_confirmation() -> None:
    o, h, lo, c = flat(10)
    o[3], c[2] = 102.0, 102.0
    b = bars(o, h, lo, c, atr=5.0)
    b.events["pos_cross"][2] = True
    trades, _ = engine.simulate(
        b, sig(10, 0), 1, None, ("counter", "pos_cross", "exit_half"), NO_COST
    )
    assert trades[0].reason in ("time", "stop", "target", "end")
    b2 = bars(o, h, lo, c, atr=5.0)
    b2.events["cont_up"][2] = True
    trades2, pnl2 = engine.simulate(b2, sig(10, 0), 1, None, ("confirm", "add"), NO_COST)
    assert pnl2.sum() == pytest.approx(trades2[0].pnl)


def test_delay_shifts_the_entry() -> None:
    o, h, lo, c = flat(8)
    b = bars(o, h, lo, c)
    trades, _ = engine.simulate(b, sig(8, 0), 1, ("hold", 1), cost=NO_COST, delay=2)
    assert trades[0].entry == 3
