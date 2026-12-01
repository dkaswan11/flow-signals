"""ADD v4.0 port: hand-built bars (docs/ADR.md)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from flow_signals.preregister_add import ADD, N_TRIALS, TICK
from flow_signals.signals import add
from flow_signals.signals.add import Carry, _Machine

QUIET = (100.0, 100.5, 99.5, 100.0, 1.0, False)  # o h l c delta climax


def _long_rows() -> list[tuple[float, float, float, float, float, bool]]:
    """Primary sell climax below -2SD, a weaker lower low (secondary), a sweep of that low on
    a red bar, then a green bar closing back above it."""

    return [
        *[QUIET] * 5,
        (99.5, 99.6, 97.5, 98.0, -100.0, True),  # 5 primary
        (98.0, 98.1, 97.0, 97.4, -50.0, False),  # 6 secondary: ref 97.0
        (97.5, 98.0, 97.2, 97.8, 5.0, False),  # 7 no sweep
        (97.5, 97.6, 96.8, 97.1, -5.0, False),  # 8 sweep (red bar, no entry)
        (97.1, 97.7, 96.9, 97.6, 5.0, False),  # 9 confirm: green, close > 97.0
    ]


def _mirror(rows):  # noqa: ANN001, ANN202
    """Reflect prices around 100 (high <-> low) and flip delta: a short scenario."""

    return [(200 - o, 200 - lo, 200 - h, 200 - c, -d, x) for o, h, lo, c, d, x in rows]


def _run(rows, params=ADD, carry=None, day=None, sess=None, tick=0.01):  # noqa: ANN001, ANN202
    o, h, lo, c, d, x = (np.array(col) for col in zip(*rows, strict=True))
    n = len(c)
    bands = tuple(np.full(n, v) for v in (101.0, 99.0, 102.0, 98.0))  # u1 l1 u2 l2
    m = _Machine(params, tick, carry or Carry())
    m.run(
        o,
        h,
        lo,
        c,
        d,
        np.ones(n, dtype=bool) if sess is None else sess,
        np.zeros(n, dtype=int) if day is None else day,
        x.astype(bool),
        np.zeros(n),
        bands,
    )
    return m


def test_trial_count_is_85() -> None:
    assert N_TRIALS == 85 and TICK["BTCUSDT"] == 0.1


def test_long_entry_after_sweep_and_reclaim() -> None:
    m = _run(_long_rows())
    assert np.flatnonzero(m.signal).tolist() == [9]
    assert m.signal[9] == 1 and m.band[9] == 2
    assert m.stop[9] == pytest.approx(96.79)  # deepest sweep 96.8 - 1 tick
    assert m.target[9] == pytest.approx(97.6 + 2 * (97.6 - 96.79))
    assert (m.n_primary, m.n_secondary, m.n_sweeps) == (1, 1, 1)
    assert m.active == 1


def test_short_mirror() -> None:
    m = _run(_mirror(_long_rows()))
    assert m.signal[9] == -1
    assert m.stop[9] == pytest.approx(200 - 96.79)
    assert m.target[9] == pytest.approx((200 - 97.6) - 2 * ((200 - 96.79) - (200 - 97.6)))


def test_sweep_bar_itself_cannot_confirm() -> None:
    rows = _long_rows()[:8]
    rows.append((97.0, 97.6, 96.8, 97.5, 5.0, False))  # sweeps AND closes green above ref
    m = _run(rows)
    assert not m.signal.any()
    m2 = _run([*rows, (97.4, 97.8, 97.1, 97.7, 5.0, False)])  # next green bar confirms
    assert np.flatnonzero(m2.signal).tolist() == [9]


def test_separate_candle_off_allows_same_bar() -> None:
    rows = _long_rows()[:8]
    rows.append((97.0, 97.6, 96.8, 97.5, 5.0, False))
    m = _run(rows, {**ADD, "require_separate_candle": False})
    assert m.signal[8] == 1


def test_no_sweep_within_30_bars_expires() -> None:
    rows = _long_rows()[:7]
    rows += [(97.5, 98.0, 97.2, 97.8, 5.0, False)] * 31
    rows += [(97.5, 97.6, 96.8, 97.1, -5.0, False), (97.1, 97.7, 96.9, 97.6, 5.0, False)]
    assert not _run(rows).signal.any()
    rows_ok = _long_rows()[:7] + [(97.5, 98.0, 97.2, 97.8, 5.0, False)] * 29 + rows[-2:]
    assert _run(rows_ok).signal.any()


def test_no_confirmation_within_10_bars_of_first_sweep_expires() -> None:
    rows = _long_rows()[:9]
    rows += [(97.1, 97.2, 96.9, 97.0, -1.0, False)] * 10  # red, at the ref
    rows.append((97.1, 97.7, 96.9, 97.6, 5.0, False))  # 11 bars after the sweep
    assert not _run(rows).signal.any()


def test_secondary_must_be_weaker() -> None:
    rows = _long_rows()
    rows[6] = (98.0, 98.1, 97.0, 97.4, -95.0, False)  # |95| > 0.9 * 100
    m = _run(rows[:7])
    assert m.n_secondary == 0 and m.pending == 0


def test_one_trade_at_a_time_until_internal_stop() -> None:
    rows = _long_rows()
    second = _long_rows()[5:]
    far = {**ADD, "rr": 10.0}  # target out of reach, so only the stop can free the trade
    blocked = _run(rows + second, far)  # still in the first trade: no second setup
    assert np.flatnonzero(blocked.signal).tolist() == [9] and blocked.n_primary == 1
    stop_bar = (97.0, 97.1, 96.7, 96.9, -1.0, False)  # low 96.7 <= stop 96.79
    freed = _run([*rows, stop_bar, *second], far)
    assert np.flatnonzero(freed.signal).tolist() == [9, 15]


def test_one_sd_band_and_toggle() -> None:
    rows = _long_rows()
    # Lift every price by 1 so the setup lows pierce -1SD (99) but not -2SD (98).
    rows = [(o + 1.0, h + 1.0, lo + 1.0, c + 1.0, d, x) for o, h, lo, c, d, x in rows]
    m = _run(rows)
    assert m.signal[9] == 1 and m.band[9] == 1
    assert not _run(rows, {**ADD, "use_sd1": False}).signal.any()


def test_new_day_clears_pending_setup() -> None:
    rows = _long_rows()
    day = np.array([0] * 8 + [1, 1])
    assert not _run(rows, day=day).signal.any()


def test_carry_blocks_detection_in_next_call() -> None:
    assert _run(_long_rows()).carry_out() == Carry(1, pytest.approx(96.79), pytest.approx(99.22))
    carry = Carry(1, 90.0, 110.0)  # an open long whose levels the next bars never touch
    assert not _run(_long_rows(), carry=carry).signal.any()
    freed = _run([(91.0, 91.0, 89.0, 90.5, -1.0, False), *_long_rows()], carry=carry)
    assert np.flatnonzero(freed.signal).tolist() == [10]


def _random_bars(n: int, seed: int) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    ts = int(pd.Timestamp("2024-03-01", tz="UTC").value // 10**6) + 60_000 * np.arange(n)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, n)))
    o = np.concatenate(([100.0], c[:-1]))
    h = np.maximum(o, c) * (1 + rng.exponential(0.0008, n))
    lo = np.minimum(o, c) * (1 - rng.exponential(0.0008, n))
    v = rng.lognormal(3, 1, n)
    return {"ts": ts, "o": o, "h": h, "lo": lo, "c": c, "v": v}


def test_compute_no_look_ahead_and_finds_signals() -> None:
    b = _random_bars(6 * 1440, 7)
    delta = add.tv_delta(b["o"], b["c"], b["v"])
    full = add.compute(b["ts"], b["o"], b["h"], b["lo"], b["c"], b["v"], delta, 0.01)
    assert full.signal.any()
    cut = 4 * 1440 + 333
    part = add.compute(*(b[k][:cut] for k in ("ts", "o", "h", "lo", "c", "v")), delta[:cut], 0.01)
    assert np.array_equal(full.signal[:cut], part.signal)
    assert np.allclose(full.stop[:cut], part.stop, equal_nan=True)
    # Signals only in session, stops on the right side of the signal close.
    idx = np.flatnonzero(full.signal)
    side = full.signal[idx]
    assert (side * (b["c"][idx] - full.stop[idx]) > 0).all()
    assert (side * (full.target[idx] - b["c"][idx]) > 0).all()


def test_compute_carry_matches_one_pass() -> None:
    b = _random_bars(6 * 1440, 11)
    delta = add.tv_delta(b["o"], b["c"], b["v"])
    cols = ("ts", "o", "h", "lo", "c", "v")
    full = add.compute(*(b[k] for k in cols), delta, 0.01)
    cut = 3 * 1440  # a UTC day boundary
    a = add.compute(*(b[k][:cut] for k in cols), delta[:cut], 0.01)
    rest = add.compute(*(b[k][cut:] for k in cols), delta[cut:], 0.01, carry=a.carry)
    # Percentile warm-up and VWAP both restart at the cut; the cut is out of session
    # (00:00 UTC), and 50 bars pass before the 08:00 UTC session open.
    assert np.array_equal(full.signal, np.concatenate((a.signal, rest.signal)))
