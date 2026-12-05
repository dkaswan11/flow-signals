"""Round-2 modules on synthetic data: gates, next-open book weights, magnitude, meta-label leakage
guard, 60m entry timing."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from flow_signals.startupio import atoms, engine, r2, r2book, r2entry, r2meta
from flow_signals.startupio.load import FLAGS


def make(sym: str, tf: str, times: list, o: list[float], h=None, lo=None, c=None) -> atoms.Bars:
    n = len(o)
    o = np.array(o, float)
    h = np.array(h if h is not None else o + 1.0, float)
    lo = np.array(lo if lo is not None else o - 1.0, float)
    c = np.array(c if c is not None else o, float)
    t = pd.Series(pd.to_datetime(times))
    b = atoms.Bars(
        sym,
        tf,
        "eq",
        t.to_numpy(),
        t.dt.strftime("%Y-%m-%d").to_numpy(),
        np.arange(n),
        o,
        h,
        lo,
        c,
        np.full(n, 1.0),
        np.full(n, np.nan),
        np.full(n, np.nan),
        np.zeros(n),
        np.zeros(n, dtype=int),
        {k: np.zeros(n, dtype=bool) for k in FLAGS},
    )
    atoms.build_atoms(b)
    return b


def test_state_and_trigger_follow_the_frozen_definition() -> None:
    b = make("SPY", "1D", pd.bdate_range("2026-01-05", periods=6), [10.0] * 6)
    b.flags["cont_up"][1] = b.flags["neg_cross"][2] = True
    b.lvl[:] = 3
    atoms.build_atoms(b)
    assert r2.state(b, "S").tolist() == [False, False, True, True, True, True]
    b.events["cont_up"][4] = True
    assert r2.trigger(b, "S", 1).tolist() == [False, False, True, False, True, False]


def test_book_uses_next_open_returns_and_charges_turnover() -> None:
    b = make("AAA", "1D", pd.bdate_range("2026-01-05", periods=4), [100.0, 110.0, 121.0, 121.0])
    rets = pd.DataFrame({"AAA": r2book.open_to_open(b)})
    w = pd.DataFrame({"AAA": [1.0, 0.0, 0.0, 0.0]}, index=rets.index)
    pnl = r2book.book(w, rets, {"AAA": engine.Costs(0.001)})
    assert pnl.iloc[0] == pytest.approx(0.10 - 0.001)
    assert pnl.iloc[1] == pytest.approx(-0.001)


def test_top_n_and_weekly_rebalance_days() -> None:
    days = pd.bdate_range("2026-01-05", periods=10).strftime("%Y-%m-%d")
    scores = pd.DataFrame({"A": range(10), "B": range(10, 0, -1)}, index=days, dtype=float)
    w = r2book.top_n_weights(scores, 1, weekly=False)
    assert w.loc[days[0], "B"] == 1.0 and w.loc[days[9], "A"] == 1.0
    assert r2book.week_ends(pd.Index(days)).tolist() == [False] * 4 + [True] + [False] * 4 + [True]


def test_magnitude_frame_and_clustered_diff() -> None:
    rng = np.random.default_rng(0)
    px = 100 * np.cumprod(1 + rng.normal(0, 0.01, 200))
    b = make("AAA", "1D", pd.bdate_range("2025-01-01", periods=200), px.tolist())
    ev = np.zeros(200, dtype=bool)
    ev[::10] = True
    df = r2book.magnitude(b, ev, 5)
    out = r2book.clustered_diff(df, "move_atr", draws=200)
    assert out["events"] > 0 and out["ci95"][0] <= out["event_minus_other"] <= out["ci95"][1]


def test_meta_label_trains_only_on_exits_before_the_block() -> None:
    rng = np.random.default_rng(1)
    n = 300
    entry = pd.bdate_range("2024-01-01", periods=n).strftime("%Y-%m-%d").to_numpy()
    exit_ = pd.bdate_range("2024-01-08", periods=n).strftime("%Y-%m-%d").to_numpy()
    x = rng.normal(size=(n, 3))
    y = (x[:, 0] > 0).astype(float)
    take, tested = r2meta.walk_forward_take(
        entry, exit_, x, y, [("2024-10-01", "2025-02-28")], "logit"
    )
    assert tested.sum() > 0 and not tested[entry < "2024-10-01"].any()
    assert (take[tested] == (x[tested, 0] > 0)).mean() > 0.9
    tree_take, _ = r2meta.walk_forward_take(
        entry, exit_, x, y, [("2024-10-01", "2025-02-28")], "tree"
    )
    assert (tree_take[tested] == (x[tested, 0] > 0)).mean() > 0.8


def test_entry_timing_never_uses_the_signal_day_hours() -> None:
    days = pd.bdate_range("2026-01-05", periods=3)
    d = make("AAA", "1D", days, [100.0, 100.0, 100.0])
    hours = [day + pd.Timedelta(hours=9.5 + k) for day in days for k in range(7)]
    o = [100.0] * 7 + [101, 102, 103, 104, 105, 106, 107] + [107.0] * 7
    hb = make("AAA", "1H", hours, o)
    hb.events["cont_up"][3] = True
    hb.events["cont_up"][9] = True
    sig = np.array([True, False, False])
    fills = r2entry.simulate(d, hb, sig, "cont_up", 1, engine.Costs(0.0))
    assert (
        fills[0].filled
        and fills[0].entry == 104.0
        and fills[0].entry_day == days[1].strftime("%Y-%m-%d")
    )
    base = r2entry.simulate(d, hb, sig, "open", 1, engine.Costs(0.0))
    assert base[0].entry == 101.0
