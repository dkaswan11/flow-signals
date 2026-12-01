"""ADD forward paper ledger: offline tests (no network)."""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from flow_signals import paper_add as pa
from flow_signals.preregister_add import COSTS
from flow_signals.signals import add
from flow_signals.studies import adr_trades as at


def _day_frame(day: date, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n = 1440
    t0 = int(pd.Timestamp(day.isoformat(), tz="UTC").value // 10**6)
    c = 50_000 * np.exp(np.cumsum(rng.normal(0, 0.0015, n)))
    o = np.concatenate(([c[0]], c[:-1]))
    h = np.maximum(o, c) * (1 + rng.exponential(0.0006, n))
    lo = np.minimum(o, c) * (1 - rng.exponential(0.0006, n))
    v = rng.lognormal(3, 1, n)
    return pd.DataFrame(
        {
            "ts": t0 + 60_000 * np.arange(n),
            "open": o,
            "high": h,
            "low": lo,
            "close": c,
            "volume": v,
            "taker_buy_volume": v * rng.uniform(0.3, 0.7, n),
        }
    )


def _fake_fetch(missing: set[date] | None = None):  # noqa: ANN202
    calls: list[tuple[str, date]] = []

    def fetch(sym: str, day: date) -> pd.DataFrame:
        calls.append((sym, day))
        if missing and day in missing:
            raise OSError("HTTP Error 404: Not Found")
        return _day_frame(day, (sum(map(ord, sym)) * 100_003 + day.toordinal()) % 2**32)

    fetch.calls = calls  # type: ignore[attr-defined]
    return fetch


def _zip(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("x.csv", text)
    return buf.getvalue()


def test_parse_kline_zip_with_and_without_header_and_microseconds() -> None:
    row = "1764547200000,1,2,0.5,1.5,10,1764547259999,15,3,6,9,0\n"
    a = pa.parse_kline_zip(_zip(row))
    header = ",".join(pa.KLINE_COLS) + "\n"
    b = pa.parse_kline_zip(_zip(header + row))
    micro = row.replace("1764547200000", "1764547200000000", 1)
    c = pa.parse_kline_zip(_zip(micro))
    for f in (a, b, c):
        assert f["ts"].tolist() == [1764547200000]
        assert f[["open", "high", "low", "close", "volume", "taker_buy_volume"]].iloc[
            0
        ].tolist() == [1.0, 2.0, 0.5, 1.5, 10.0, 6.0]


def test_due_days_start_and_catch_up_window() -> None:
    assert pa.due_days(date(2026, 12, 1)) == []  # 12-01 isn't finished yet
    assert pa.due_days(date(2026, 12, 3)) == [date(2026, 12, 1), date(2026, 12, 2)]
    late = pa.due_days(date(2027, 1, 31))
    assert late[0] == date(2027, 1, 21) and late[-1] == date(2027, 1, 30) and len(late) == 10


def test_run_once_logs_each_day_and_symbol_once() -> None:
    now = datetime(2026, 12, 4, 14, 0, tzinfo=UTC)
    fetch = _fake_fetch()
    ledger, notes = pa.run_once(now, pa.load_ledger(Path("nope.csv")), fetch)
    keys = pa.logged_keys(ledger)
    days = ("2026-12-01", "2026-12-02", "2026-12-03")
    want = {(d, s, v) for d in days for s in pa.FORWARD["symbols"] for v in pa.FORWARD_VARIANTS}
    assert keys == want
    assert tuple(ledger.columns) == pa.COLUMNS
    again, notes2 = pa.run_once(now, ledger, _fake_fetch())
    assert len(again) == len(ledger) and notes2 == ["nothing due"]


def test_unpublished_day_is_skipped_and_retried_later() -> None:
    now = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
    ledger, notes = pa.run_once(
        now, pa.load_ledger(Path("nope.csv")), _fake_fetch({date(2026, 12, 2)})
    )
    assert {k[0] for k in pa.logged_keys(ledger)} == {"2026-12-01"}
    assert any(n.startswith("DUE BUT SKIPPED 2026-12-02") for n in notes)
    ledger2, _ = pa.run_once(now, ledger, _fake_fetch())
    assert {k[0] for k in pa.logged_keys(ledger2)} == {"2026-12-01", "2026-12-02"}
    # The earlier rows are untouched.
    old = ledger2[ledger2["day"] == "2026-12-01"].reset_index(drop=True)
    pd.testing.assert_frame_equal(old, ledger.reset_index(drop=True), check_dtype=False)


def test_day_rows_match_the_backtest_engine() -> None:
    day = date(2026, 12, 1)
    for seed in range(6):
        prev, cur = _day_frame(day - timedelta(days=1), seed), _day_frame(day, seed + 100)
        rows = pa.day_rows(day, "BTCUSDT", prev, cur, "x", ("add_v4_tv",))
        carry = pa._signals(prev, 0.1, None).carry
        out = pa._signals(cur, 0.1, carry)
        bars = pa._bars_with_close_bar(cur)
        sig = np.append(out.signal, 0)
        trades = at.simulate(
            bars, sig, np.append(out.target, np.nan), np.append(out.stop, np.nan), COSTS["lowcost"]
        )
        assert rows[0]["signals"] == int((out.signal != 0).sum())
        if not trades:
            assert len(rows) == 1 and rows[0]["side"] == 0
            continue
        assert [r["side"] for r in rows] == [t["side"] for t in trades]
        assert [r["net_bp"] for r in rows] == [round(t["net_ret"] * 1e4, 3) for t in trades]
        for r in rows:  # the script's levels: stop beyond the entry side, 2R target
            assert r["side"] * (r["target"] - r["stop"]) > 0


def test_open_trade_exits_at_last_close() -> None:
    cur = _day_frame(date(2026, 12, 1), 3)
    bars = pa._bars_with_close_bar(cur)
    assert bars.open[-1] == cur["close"].iloc[-1] and not bars.session[-1]
    n = len(cur)
    sig = np.zeros(n + 1, dtype=np.int8)
    sig[n - 3] = 1
    far_t, far_s = np.full(n + 1, 1e9), np.full(n + 1, 1.0)
    sess = bars.session.copy()
    sess[:-1] = True  # pretend the whole day is in session
    trades = at.simulate(
        at.Bars(bars.ts, bars.open, bars.high, bars.low, bars.close, bars.day, sess),
        sig,
        far_t,
        far_s,
        COSTS["gross"],
    )
    assert trades[0]["exit_px"] == cur["close"].iloc[-1] and trades[0]["reason"] == "time"


def test_save_ledger_is_atomic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "paper" / "add_ledger.csv"
    ledger, _ = pa.run_once(
        datetime(2026, 12, 2, 9, tzinfo=UTC), pa.load_ledger(path), _fake_fetch()
    )
    pa.save_ledger(ledger, path)
    original = path.read_bytes()
    assert not path.with_suffix(".csv.tmp").exists()
    pd.testing.assert_frame_equal(
        pa.load_ledger(path), ledger.reset_index(drop=True), check_dtype=False
    )

    def boom(*_a, **_k) -> None:  # noqa: ANN002, ANN003
        raise OSError("disk full")

    monkeypatch.setattr(pd.DataFrame, "to_csv", boom)
    with pytest.raises(OSError):
        pa.save_ledger(ledger, path)
    assert path.read_bytes() == original  # the forward record survives a failed write


def test_summary_counts_trades_only() -> None:
    ledger = pd.DataFrame(
        [
            {"day": "2026-12-01", "symbol": "BTCUSDT", "variant": "a", "side": 0, "net_bp": None},
            {"day": "2026-12-01", "symbol": "ETHUSDT", "variant": "a", "side": 1, "net_bp": -12.0},
            {"day": "2026-12-02", "symbol": "ETHUSDT", "variant": "b", "side": -1, "net_bp": 30.0},
        ]
    )
    assert pa.summary(ledger) == {
        "days_logged": 3,
        "net_bp_by_variant": {"a": -12.0, "b": 30.0},
        "trades": 2,
        "avg_net_bp": 9.0,
        "sum_net_bp": 18.0,
    }


def test_forward_variant_is_the_primary() -> None:
    assert pa.FORWARD["variant"] == "add_v4_tv"
    assert isinstance(add.Carry(), add.Carry)


def test_three_forward_variants_and_partial_catch_up() -> None:
    assert pa.FORWARD_VARIANTS == ("add_v4_tv", "add_sweep_pd", "add_15m")
    now = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
    full, _ = pa.run_once(now, pa.load_ledger(Path("nope.csv")), _fake_fetch())
    assert set(full["variant"]) == set(pa.FORWARD_VARIANTS)
    plain_only = full[full["variant"] == "add_v4_tv"].reset_index(drop=True)
    topped, notes = pa.run_once(now, plain_only, _fake_fetch())
    assert len(topped) == len(full) and not any("SKIPPED" in n for n in notes)


def test_sweep_pd_keeps_only_labels_that_swept_the_prior_day() -> None:
    day = date(2026, 12, 1)
    for seed in range(6):
        prev, cur = _day_frame(day - timedelta(days=1), seed), _day_frame(day, seed + 100)
        out = pa._signals(cur, 0.1, pa._signals(prev, 0.1, None).carry)
        kept = pa._sweep_pd(out, cur, prev, 0.1)
        assert set(np.flatnonzero(kept)) <= set(np.flatnonzero(out.signal))
        pdl, pdh = prev["low"].min(), prev["high"].max()
        for i in np.flatnonzero(kept):
            ext = out.stop[i] + kept[i] * 0.1
            assert ext < pdl if kept[i] == 1 else ext > pdh
        assert not pa._sweep_pd(out, cur, None, 0.1).any()


def test_15m_logs_only_this_days_labels() -> None:
    day = date(2026, 12, 1)
    first = pd.Timestamp("2026-12-01", tz="UTC")
    for seed in range(4):
        prev, cur = _day_frame(day - timedelta(days=1), seed), _day_frame(day, seed + 100)
        rows = pa._rows_15m(day, "BTCUSDT", prev, cur, 0.1, "x")
        assert rows and all(r["variant"] == "add_15m" for r in rows)
        assert all(pd.Timestamp(r["signal_ts"]) >= first for r in rows if r["side"] != 0)
