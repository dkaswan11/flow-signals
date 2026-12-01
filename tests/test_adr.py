"""ADR V7 port: hand-built bars (docs/ADR.md)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from flow_signals.preregister_adr import ADR, COSTS
from flow_signals.signals import adr
from flow_signals.studies import adr_trades as at

T0 = int(pd.Timestamp("2024-01-10 09:00", tz="UTC").value // 10**6)  # 01:00 PST


def test_tv_delta_follows_tradingview_up_down_rule() -> None:
    o = np.array([10.0, 10.0, 10.0, 10.0])
    c = np.array([11.0, 9.0, 10.0, 10.0])  # up, down, doji below prior close, doji == prior
    v = np.array([5.0, 6.0, 7.0, 8.0])
    c2 = np.array([11.0, 9.0, 9.0, 9.0])
    o2 = np.array([10.0, 10.0, 9.0, 9.0])
    assert adr.tv_delta(o, c, v).tolist()[:2] == [5.0, -6.0]
    # bar 2: close 9 == open 9, prior close 9 -> up; bar 3 same.
    assert adr.tv_delta(o2, c2, v).tolist() == [5.0, -6.0, 7.0, 8.0]
    o3 = np.array([10.0, 9.5])
    c3 = np.array([10.0, 9.5])  # second doji closes below the prior close -> down
    assert adr.tv_delta(o3, c3, np.array([1.0, 2.0])).tolist()[1] == -2.0


def test_taker_delta() -> None:
    assert adr.taker_delta(np.array([10.0]), np.array([7.0])).tolist() == [4.0]


def test_prior_percentile_is_nearest_rank_over_previous_bars_only() -> None:
    x = np.arange(1.0, 13.0)  # 1..12
    out = adr.prior_percentile(x, 10, 95, chunk=3)
    assert np.isnan(out[:10]).all()
    # bar 10 sees 1..10: rank ceil(9.5)=10 -> 10. bar 11 sees 2..11 -> 11.
    assert out[10] == 10.0 and out[11] == 11.0
    assert adr.prior_percentile(x, 10, 90)[10] == 9.0  # rank ceil(9) = 9


def test_day_vwap_matches_direct_formula_and_resets() -> None:
    h = np.array([11.0, 12.0, 13.0, 50.0])
    lo = np.array([9.0, 10.0, 11.0, 48.0])
    c = np.array([10.0, 11.0, 12.0, 49.0])
    v = np.array([1.0, 2.0, 3.0, 4.0])
    day = np.array([1, 1, 1, 2])
    vwap, sd = adr.day_vwap(h, lo, c, v, day)
    src = (h + lo + c) / 3
    w = v[:3] / v[:3].sum()
    mean = float((w * src[:3]).sum())
    assert vwap[2] == pytest.approx(mean)
    assert sd[2] == pytest.approx(np.sqrt((w * src[:3] ** 2).sum() - mean**2))
    assert vwap[3] == pytest.approx(49.0) and sd[3] == 0.0


def test_session_is_00_to_16_los_angeles_end_exclusive_across_dst() -> None:
    stamps = pd.to_datetime(
        [
            "2024-01-10 07:59",
            "2024-01-10 08:00",
            "2024-01-10 23:59",
            "2024-01-11 00:00",
            "2024-07-10 07:00",
            "2024-07-10 22:59",
            "2024-07-10 23:00",
        ],
        utc=True,
    )
    ms = np.array([pd.Timestamp(x).value // 10**6 for x in stamps])
    assert adr.in_session(ms).tolist() == [False, True, True, False, True, True, False]


def _scenario() -> dict[str, np.ndarray]:
    """60 quiet bars around 100, then a sell climax below -2SD, a weaker lower low, and a
    bullish reclaim of -2SD. One UTC day, all in session."""

    rows: list[tuple[float, float, float, float, float]] = []  # o h l c delta
    for k in range(60):
        px = 100.0 + (0.05 if k % 2 else -0.05)
        rows.append((px, px + 0.05, px - 0.05, px, 1.0 if k % 2 else -1.0))
    rows += [
        (99.9, 99.9, 98.0, 98.2, -50.0),  # 60 primary: huge volume, sold into -2SD
        (98.2, 98.3, 97.0, 97.1, -20.0),  # 61 lower low, weaker selling -> secondary
        (97.1, 97.4, 97.1, 97.3, 6.0),  # 62 buyers, still below -2SD
        (97.3, 98.8, 97.3, 98.7, 7.0),  # 63 reclaim -2SD, up, above prior close
        (98.7, 98.9, 98.6, 98.8, 2.0),
    ]
    arr = np.array(rows)
    o, h, lo, c, d = (arr[:, k] for k in range(5))
    vol = np.abs(d) * 1.2
    vol[:60] = 10.0
    return {
        "o": o,
        "h": h,
        "l": lo,
        "c": c,
        "d": d,
        "v": vol,
        "ts": T0 + 60_000 * np.arange(len(o)),
    }


def _run(s: dict[str, np.ndarray], params: dict | None = None) -> adr.AdrOutput:
    return adr.compute(
        s["ts"],
        s["o"],
        s["h"],
        s["l"],
        s["c"],
        s["v"],
        s["d"],
        params or ADR,
        day=np.zeros(len(s["o"]), dtype=int),
        session=np.ones(len(s["o"]), dtype=bool),
    )


def test_long_reversal_confirms_on_reclaim_bar_with_fixed_target_and_stop() -> None:
    s = _scenario()
    out = _run(s)
    assert s["l"][60] < out.lower2[60]  # the climax really is beyond -2SD
    fired = np.flatnonzero(out.signal)
    assert fired.tolist() == [63]
    assert out.signal[63] == 1 and out.band[63] == 2
    assert out.stop[63] == pytest.approx(97.0)  # auction extreme = the secondary low
    assert out.target[63] == pytest.approx(out.lower1[63])
    assert out.n_primary == 1 and out.n_secondary == 1


def test_no_secondary_no_signal() -> None:
    s = _scenario()
    s["d"][61] = -60.0  # the lower low is sold harder: no delta divergence
    s["v"][61] = 72.0
    assert not _run(s).signal.any()


def test_no_look_ahead_signal_unchanged_when_future_bars_change() -> None:
    s = _scenario()
    base = _run(s).signal[:64].copy()
    s["c"][64], s["l"][64], s["d"][64] = 90.0, 89.0, -999.0
    assert (_run(s).signal[:64] == base).all()
    short = {k: v[:64] for k, v in s.items()}
    assert (_run(short).signal == base).all()


def test_out_of_session_resets_setup() -> None:
    s = _scenario()
    sess = np.ones(len(s["o"]), dtype=bool)
    sess[62] = False
    out = adr.compute(
        s["ts"],
        s["o"],
        s["h"],
        s["l"],
        s["c"],
        s["v"],
        s["d"],
        ADR,
        day=np.zeros(len(s["o"]), dtype=int),
        session=sess,
    )
    assert not out.signal.any()


def _bars(o, h, lo, day=None, sess=None) -> at.Bars:  # noqa: ANN001
    n = len(o)
    return at.Bars(
        np.arange(n) * 60_000 + T0,
        np.array(o, float),
        np.array(h, float),
        np.array(lo, float),
        np.array(o, float),
        np.zeros(n, int) if day is None else np.array(day),
        np.ones(n, bool) if sess is None else np.array(sess),
    )


def test_trade_hits_target_and_pays_costs_without_target_slippage() -> None:
    b = _bars([100, 100, 101, 102], [100, 100.5, 103, 103], [100, 99.5, 100.5, 101])
    sig = np.array([1, 0, 0, 0])
    tr = at.simulate(b, sig, np.full(4, 102.0), np.full(4, 98.0), COSTS["lowcost"])
    assert len(tr) == 1 and tr[0]["reason"] == "target" and tr[0]["exit_px"] == 102.0
    c_in = 0.0005 + 0.0001 + 0.0001
    c_out = (0.0005 + 0.0001) * 102.0 / 100.0
    assert tr[0]["net_ret"] == pytest.approx(0.02 - c_in - c_out)
    assert tr[0]["risk"] == pytest.approx(0.02)


def test_stop_fills_first_when_both_touched_and_gap_fills_at_open() -> None:
    b = _bars([100, 100, 100], [100, 103, 100], [100, 97, 100])
    tr = at.simulate(b, np.array([1, 0, 0]), np.full(3, 102.0), np.full(3, 98.0), COSTS["gross"])
    assert tr[0]["reason"] == "stop" and tr[0]["exit_px"] == 98.0
    b2 = _bars([100, 96, 95], [100, 96, 95], [100, 95, 94])
    tr2 = at.simulate(b2, np.array([-1, 0, 0]), np.full(3, 98.0), np.full(3, 101.0), COSTS["gross"])
    assert tr2[0]["reason"] == "target" and tr2[0]["exit_px"] == 96.0  # gap through target


def test_time_exit_on_new_day_and_one_position_at_a_time() -> None:
    b = _bars(
        [100, 100, 100.5, 101, 101],
        [100, 100.6, 100.7, 101, 101],
        [100, 99.6, 100.2, 101, 101],
        day=[0, 0, 0, 1, 1],
    )
    sig = np.array([1, 1, 0, 0, 0])
    tr = at.simulate(b, sig, np.full(5, 105.0), np.full(5, 90.0), COSTS["gross"])
    assert len(tr) == 1 and tr[0]["reason"] == "time" and tr[0]["exit_px"] == 101.0


def test_daily_returns_book_on_exit_day_with_zero_days() -> None:
    trades = [{"exit_ts": T0, "net_ret": 0.01}, {"exit_ts": T0 + 1000, "net_ret": -0.004}]
    r = at.daily_returns(trades, "2024-01-09", "2024-01-11")
    assert r.tolist() == pytest.approx([0.0, 0.006, 0.0])


def test_day_chunks_give_the_same_signals_as_one_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _scenario()
    day = np.repeat([0, 1], [40, len(s["o"]) - 40])
    s2 = {k: np.concatenate([v, v]) for k, v in s.items()}
    day2 = np.concatenate([day, day + 2])
    sess = np.ones(len(day2), dtype=bool)
    args = (s2["ts"], s2["o"], s2["h"], s2["l"], s2["c"], s2["v"], s2["d"], ADR)
    one = adr.compute(*args, day=day2, session=sess)
    monkeypatch.setattr(adr, "CHUNK_BARS", 30)
    many = adr.compute(*args, day=day2, session=sess)
    assert len(adr._day_chunks(day2, 30)) > 1
    assert (one.signal == many.signal).all() and one.n_primary == many.n_primary
