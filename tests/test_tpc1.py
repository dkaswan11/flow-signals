"""TPC-1 v1.1 and the combined book, all offline (fake transport, fixture FRED/DIX text)."""

from __future__ import annotations

import importlib.util
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from flow_signals.book import report as breport
from flow_signals.book import risk as brisk
from flow_signals.book import state as bstate
from flow_signals.data.alpaca import AlpacaKeys
from flow_signals.greeks.chain import Contract
from flow_signals.tpc1 import greektags, ledger, outcomes, portfolio, runner, scan, signals
from flow_signals.tpc1.calendar import calendar_clear
from flow_signals.tpc1.rules import RULES, UNIVERSE
from flow_signals.vps1 import broker as br
from flow_signals.vps1.rules import NY

KEYS = AlpacaKeys("test-key-id", "test-secret")
LAST = "2026-12-03"


class Fake:
    """Records calls; simulates paper order states keyed by the order id it hands out."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Any]] = []
        self.orders: dict[str, dict[str, Any]] = {}
        self.fill_px: dict[str, float] = {}

    def __call__(self, method: str, url: str, headers: dict[str, str], body: bytes | None) -> Any:
        payload = json.loads(body) if body else None
        self.calls.append((method, url, payload))
        path = url.split("?", 1)[0]
        if path.endswith("/v2/orders") and method == "POST":
            oid = f"o{len(self.orders) + 1}"
            self.orders[oid] = {"id": oid, "status": "new", "payload": payload}
            return self.orders[oid]
        if "/v2/orders/" in path:
            oid = path.rsplit("/", 1)[1]
            if method == "DELETE":
                self.orders[oid]["status"] = "canceled"
                return {}
            return self.orders[oid]
        if "/trades/latest" in path:
            return {"trade": {"p": 100.0}}
        return {}

    def fill(self, oid: str, px: float) -> None:
        self.orders[oid].update(status="filled", filled_avg_price=str(px), filled_at=LAST)


def bars(n: int = 300, drop_days: int = 3, scale: float = 1.0, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    days = pd.bdate_range(end=LAST, periods=n).strftime("%Y-%m-%d")
    c = 100.0 * scale * np.cumprod(1.0 + 0.0015 + rng.normal(0, 0.004, n))
    for k in range(drop_days):
        c[n - drop_days + k] = c[n - drop_days + k - 1] * 0.985
    o = np.concatenate(([c[0]], c[:-1]))
    return pd.DataFrame(
        {
            "date": days,
            "open": o,
            "high": np.maximum(o, c) * 1.003,
            "low": np.minimum(o, c) * 0.997,
            "close": c,
            "volume": 1e6,
        }
    )


def universe_feats() -> dict[str, pd.DataFrame]:
    return {s: signals.features(bars(seed=i, scale=1 + i / 10)) for i, s in enumerate(UNIVERSE)}


def fred_get(url: str) -> str:
    days = pd.bdate_range(end=LAST, periods=300).strftime("%Y-%m-%d")
    if "VIXCLS" in url:
        vals = [14 + (i % 7) for i in range(299)] + [15]
    elif "VXVCLS" in url:
        vals = [17.0] * 300
    elif "DGS3MO" in url:
        vals = [4.0] * 300
    else:
        raise OSError("SqueezeMetrics down")
    return "observation_date,X\n" + "\n".join(f"{d},{v}" for d, v in zip(days, vals, strict=True))


def broker(dry: bool = True, fake: Fake | None = None) -> br.PaperBroker:
    return br.PaperBroker(KEYS, dry_run=dry, transport=fake or Fake())


# ---------------------------------------------------------------- signals (fixtures, no look-ahead)


def test_wilder_rsi2_matches_hand_computation() -> None:
    rsi = signals.wilder_rsi(pd.Series([10.0, 11.0, 10.5, 10.0, 11.0]), 2)
    assert np.isnan(rsi.iloc[1])
    assert rsi.iloc[2:].round(3).tolist() == [66.667, 40.0, 76.923]


def test_wilder_atr_matches_hand_computation() -> None:
    h, lo = pd.Series([11.0, 12, 12, 11]), pd.Series([9.0, 10, 10.5, 9.5])
    c = pd.Series([10.0, 11, 11.5, 10])
    atr = signals.wilder_atr(h, lo, c, 2)
    assert atr.iloc[2] == pytest.approx(1.75) and atr.iloc[3] == pytest.approx(1.875)


def test_features_are_point_in_time() -> None:
    full = bars()
    a = signals.features(full.iloc[:250].reset_index(drop=True))
    b = signals.features(full).iloc[:250]
    num = [c for c in a.columns if c not in ("date", "div14")]
    pd.testing.assert_frame_equal(a[num], b[num].reset_index(drop=True))
    assert (a["div14"] == b["div14"].reset_index(drop=True)).all()


def test_shifting_features_forward_does_not_help() -> None:
    f = signals.features(bars(n=400, drop_days=0))
    fwd = f["close"].shift(-1) / f["close"] - 1.0
    honest = f["ret"].corr(fwd)
    leaked = f["ret"].shift(-1).corr(fwd)
    assert leaked > 0.5 > abs(honest)


# ---------------------------------------------------------------- scan, grades, confluences


def test_grades() -> None:
    assert scan.grade_of(True, True, 5.0, 4) == "A"
    assert scan.grade_of(True, True, 5.0, 3) == "B"
    assert scan.grade_of(True, False, 15.0, 6) == "N"
    assert scan.grade_of(False, True, 5.0, 6) == "N"
    assert scan.grade_of(False, False, 5.0, 6) is None


def test_confluences_go_na_on_missing_inputs() -> None:
    f = universe_feats()
    r = scan.at_day(f["XLK"], LAST)
    reg = scan.Regime(None, None, None, None, None, None)
    cs = scan.confluences("XLK", r, None, None, reg, date(2026, 12, 3))
    assert cs["C1"] is None and cs["C2"] is None and cs["C3"] is None and cs["C6"] is None
    assert cs["C5"] is False


def test_calendar_c5_sees_nfp_and_fomc() -> None:
    assert calendar_clear(date(2026, 12, 2)) is False
    assert calendar_clear(date(2026, 11, 30)) is True
    assert calendar_clear(date(2027, 12, 6)) is None


# ---------------------------------------------------------------- sizing, slots, limits


def test_sizing_risk_and_notional_cap() -> None:
    assert portfolio.shares_for(2.0, 100.0) == 9
    assert portfolio.shares_for(2.0, 100.0, 0.5) == 4
    assert portfolio.shares_for(0.1, 100.0) == 12
    assert portfolio.shares_for(0.0, 100.0) == 0


def _setup(sym: str, score: int, rsi2: float, grade: str = "A") -> scan.Setup:
    row = {"symbol": sym, "atr14": 2.0, "close": 100.0, "gex_neg": "0", "iv_stress": "0"}
    return scan.Setup(row, grade, score, rsi2)


def test_select_priority_slots_and_groups() -> None:
    s = [
        _setup("XLV", 4, 5.0),
        _setup("XLK", 6, 3.0),
        _setup("SMH", 5, 2.0),
        _setup("XLU", 4, 1.0),
        _setup("XLP", 2, 1.0, "B"),
    ]
    state = portfolio.BookState(("AAPL",), 5000.0, 5000.0, 0.0)
    taken = portfolio.select_trades(s, state)
    assert [t.row["symbol"] for t in taken] == ["XLK", "XLU"]
    reasons = {x.row["symbol"]: x.skip_reason for x in s}
    assert reasons["SMH"] == "group" and reasons["XLV"] == "slots_new_per_day"
    assert reasons["XLP"] == "grade"


def test_half_size_when_gex_neg_and_iv_stress_or_book_switch() -> None:
    a = _setup("XLV", 4, 5.0)
    a.row.update(gex_neg="1", iv_stress="1")
    portfolio.select_trades([a], portfolio.BookState((), 5000.0, 5000.0, 0.0))
    b = _setup("XLV", 4, 5.0)
    portfolio.select_trades([b], portfolio.BookState((), 5000.0, 5000.0, 0.0), book_mult=0.5)
    assert a.extra["shares"] == b.extra["shares"] == 4


def test_daily_loss_and_drawdown_limits() -> None:
    day = portfolio.BookState((), 5000.0, 5000.0, -100.0)
    dd = portfolio.BookState((), 4500.0, 5000.0, 0.0)
    s1, s2 = _setup("XLV", 4, 5.0), _setup("XLV", 4, 5.0)
    assert not portfolio.select_trades([s1], day) and s1.skip_reason == "daily_limit"
    assert not portfolio.select_trades([s2], dd) and s2.skip_reason == "dd_halt"


# ---------------------------------------------------------------- simulated R


def path(rows: list[tuple[float, float, float, float]], sma5: float = 1e9) -> pd.DataFrame:
    return pd.DataFrame(
        [{"open": o, "high": h, "low": lo, "close": c, "sma5": sma5} for o, h, lo, c in rows]
    )


def test_sim_target_stop_and_gap_through_stop_fills_at_open() -> None:
    hit = outcomes.simulate_exit(path([(100, 101, 99, 100), (100, 116, 99, 110)]), 100, 10)
    assert hit == outcomes.SimExit(1, 115.0, "target")
    stop = outcomes.simulate_exit(path([(100, 101, 89, 95)]), 100, 10)
    assert stop == outcomes.SimExit(0, 90.0, "stop")
    gap = outcomes.simulate_exit(path([(100, 101, 95, 96), (85, 86, 80, 84)]), 100, 10)
    assert gap == outcomes.SimExit(1, 85.0, "stop_gap")
    both = outcomes.simulate_exit(path([(100, 120, 85, 100)]), 100, 10)
    assert both.reason == "stop"


def test_sim_sma5_exits_next_open_and_time_stop() -> None:
    sma = outcomes.simulate_exit(
        path([(100, 101, 99, 100.5), (101, 102, 100, 101)], 100.0), 100, 10
    )
    assert sma == outcomes.SimExit(1, 101.0, "sma5")
    flat = [(100, 101, 99, 100)] * 9
    assert outcomes.simulate_exit(path(flat), 100, 10) == outcomes.SimExit(6, 100.0, "time")
    assert outcomes.simulate_exit(path(flat[:3]), 100, 10) is None


def test_outcome_row_nets_costs() -> None:
    f = signals.features(bars(n=320, drop_days=0))
    setup = {"setup_id": "S", "date": f["date"].iloc[290], "symbol": "SPY", "grade": "A"}
    setup["atr14"] = float(f["atr14"].iloc[290])
    row = outcomes.outcome(setup, f)
    assert row is not None and row["sim_R_net"] < row["sim_R"]
    entry, risk = row["entry_px"], RULES["stop_atr"] * setup["atr14"]
    assert row["sim_R"] - row["sim_R_net"] == pytest.approx(2 * 2e-4 * entry / risk, abs=1e-3)


# ---------------------------------------------------------------- greek tags (logged only)


def contract(k: float, cp: str, iv: float, delta: float, exp: date = date(2027, 1, 4)) -> Contract:
    sym = f"XLK{exp:%y%m%d}{cp}{int(k * 1000):08d}"
    return Contract(sym, exp, k, cp, 1.0, 1.1, None, iv, delta, iv, delta, 0.01, 0.1, -0.01)


def test_skew_rr25_and_quality() -> None:
    today = date(2026, 12, 3)
    cs = [
        contract(90, "P", 0.30, -0.25),
        contract(100, "P", 0.22, -0.50),
        contract(100, "C", 0.20, 0.50),
        contract(105, "C", 0.18, 0.26),
    ]
    assert greektags.skew(cs, 100.0, today) == pytest.approx(0.30 - 0.19)
    assert greektags.rr25(cs, today) == pytest.approx(0.18 - 0.30)
    assert greektags.atm_iv(cs, 100.0, today) == pytest.approx(0.21)
    assert greektags.quality(None, today) == "NA: chain unavailable"


def test_outage_tags_are_na_and_never_change_the_grade(tmp_path: Path) -> None:
    feats = universe_feats()
    now = datetime(2026, 12, 3, 17, 0, tzinfo=NY)
    out = runner.scan(
        now,
        broker(),
        tmp_path,
        vps_root=tmp_path / "v",
        combined=tmp_path / "c",
        get=fred_get,
        fetch=lambda s, p, g: None,
        feats=feats,
    )
    rows = ledger.setups_on(LAST, tmp_path)
    assert rows and all(r["skew"] == "NA" and r["gex"] == "" for r in rows)
    assert all(r["greek_quality_flag"] == "NA: chain unavailable" for r in rows)
    assert "SqueezeMetrics GEX unavailable" in out["notes"]
    plain = scan.scan_day(feats, date(2026, 12, 3), scan.Regime(15, 16, 0.3, 17, 8, None))
    tagged = scan.scan_day(
        feats, date(2026, 12, 3), scan.Regime(15, 16, 0.3, 17, 8, None), {"XLK": {"skew": 9}}
    )
    assert [(s.grade, s.score) for s in plain] == [(s.grade, s.score) for s in tagged]


def test_gamma_tags_use_the_reference_underlying_atr(tmp_path: Path) -> None:
    from flow_signals.greeks import gex

    feats = universe_feats()

    def fetch(sym: str, spot: float, with_gex: bool) -> greektags.ChainData:
        prof = gex.Profile(0.0, spot * 1.01, spot * 0.98, None) if with_gex else None
        return greektags.ChainData(spot, [], {}, prof)

    tags = runner.greek_tags(fetch, feats, date(2026, 12, 3), tmp_path)
    spy = feats["SPY"].iloc[-1]
    want = round(float(spy["close"]) * 0.02 / float(spy["atr14"]), 3)
    assert tags["XLK"]["dist_put_wall_atr"] == want == tags["SPY"]["dist_put_wall_atr"]
    assert tags["XLK"]["above_flip"] == 0


# ---------------------------------------------------------------- ledgers, idempotence, dry run


def test_scan_rerun_is_idempotent(tmp_path: Path) -> None:
    feats = universe_feats()
    now = datetime(2026, 12, 3, 17, 0, tzinfo=NY)
    kw = dict(vps_root=tmp_path / "v", combined=tmp_path / "c", get=fred_get, feats=feats)
    first = runner.scan(now, broker(), tmp_path, **kw)
    snap = (tmp_path / "setups.csv").read_bytes()
    second = runner.scan(now, broker(), tmp_path, **kw)
    assert (tmp_path / "setups.csv").read_bytes() == snap
    assert first["counts"] == second["counts"] and "already scanned" in second["notes"][-1]
    assert (tmp_path / "run.json").exists()
    ids = [r["setup_id"] for r in ledger.setups(tmp_path)]
    assert len(ids) == len(set(ids)) and all(i.startswith("TPC1-S-20261203-") for i in ids)


def _taken_setup(root: Path) -> None:
    row = {k: "" for k in ledger.SETUP_COLS}
    row.update(
        date=LAST,
        setup_id="TPC1-S-20261203-XLV",
        symbol="XLV",
        grade="A",
        score=5,
        atr14=2.0,
        close=100.0,
        taken=1,
        shares=9,
        size_mult=1.0,
    )
    ledger.append_new(root / "setups.csv", ledger.SETUP_COLS, [row], "setup_id")


def test_dry_run_enter_sends_nothing_and_logs_no_keys(tmp_path: Path) -> None:
    _taken_setup(tmp_path)
    fake = Fake()
    out = runner.enter(datetime(2026, 12, 4, 9, 25, tzinfo=NY), broker(True, fake), tmp_path)
    assert out[0]["action"] == "would_entry"
    assert out[0]["order"]["time_in_force"] == "opg"
    assert out[0]["order"]["client_order_id"] == "TPC1-T-20261204-XLV-1"
    assert not any("/v2/orders" in c[1] for c in fake.calls)
    for f in tmp_path.rglob("*"):
        if f.is_file():
            text = f.read_text(encoding="utf-8")
            assert "test-secret" not in text and "test-key-id" not in text


def test_dry_run_broker_refuses_order_endpoints_before_network() -> None:
    fake = Fake()
    b = broker(True, fake)
    with pytest.raises(br.DryRunViolation):
        b.submit_order(runner.entry_order("XLV", 1, "x"))
    assert fake.calls == []
    with pytest.raises(br.LiveEndpointRefused):
        br.assert_paper_url("https://api.alpaca.markets/v2/orders")


def test_paper_path_entry_fill_oco_and_close(tmp_path: Path) -> None:
    _taken_setup(tmp_path)
    fake = Fake()
    b = broker(False, fake)
    runner.enter(datetime(2026, 12, 4, 9, 25, tzinfo=NY), b, tmp_path)
    fake.fill("o1", 101.0)
    out = runner.manage(datetime(2026, 12, 4, 9, 35, tzinfo=NY), b, tmp_path, sleep=lambda s: None)
    assert out[0]["action"] == "opened"
    oco = fake.orders["o2"]["payload"]
    assert oco["order_class"] == "oco" and oco["stop_loss"]["stop_price"] == "97.00"
    assert oco["take_profit"]["limit_price"] == "107.00"
    fake.fill("o2", 107.0)
    out = runner.manage(datetime(2026, 12, 7, 9, 35, tzinfo=NY), b, tmp_path, sleep=lambda s: None)
    assert out[0] == {
        "trade_id": "TPC1-T-20261204-XLV-1",
        "action": "closed",
        "reason": "target",
        "pnl": 54.0,
    }
    assert ledger.open_positions(tmp_path) == []
    again = runner.enter(datetime(2026, 12, 4, 9, 26, tzinfo=NY), b, tmp_path)
    assert again == [] and len(fake.orders) == 2


def test_cli_paper_orders_need_the_approval_file(tmp_path: Path, monkeypatch: Any) -> None:
    path = Path(__file__).parents[1] / "scripts" / "tpc1.py"
    spec = importlib.util.spec_from_file_location("tpc1_cli", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def no_keys(*_a: Any) -> None:
        raise AssertionError("keys must not even be loaded")

    monkeypatch.setattr(mod, "load_keys", no_keys)
    assert mod.main(["enter", "--paper-orders", "--root", str(tmp_path)]) == 3
    assert mod.main(["manage", "--paper-orders", "--root", str(tmp_path)]) == 3


# ---------------------------------------------------------------- combined book


def test_combined_caps_block_and_gap_stress() -> None:
    spy = brisk.tpc_position("SPY", 10, 600.0, 570.0, 600.0, 1.0)
    nvda = brisk.tpc_position("NVDA", 7, 180.0, 170.0, 180.0, 2.0)
    assert spy.risk == 300.0 and spy.gap_loss == pytest.approx(300.0)
    assert nvda.gap_loss == pytest.approx(7 * 180 * 2 * 0.05)
    vps = brisk.vps_position(175.0, 8.0, 600.0)
    book = brisk.Book((spy, nvda))
    why = brisk.breaches(book, vps)
    assert any("open risk" in w for w in why) and any("gap stress" in w for w in why)
    assert brisk.breaches(brisk.Book(), vps) == []
    assert "VPS-1 delta" in (brisk.vps_delta_breach(brisk.Book((spy,)), vps, 600.0) or "")
    assert brisk.session_block(brisk.Book((), 9_790.0, 10_000.0, -210.0))
    assert "halt" in (brisk.session_block(brisk.Book((), 9_000.0, 10_000.0, 0.0)) or "")


def test_regime_switch() -> None:
    assert brisk.regime_switch(False, False) == (True, 1.0)
    assert brisk.regime_switch(True, False) == (False, 0.5)
    assert brisk.regime_switch(False, None) == (False, 0.5)


def test_combined_report_text_and_daily_row(tmp_path: Path) -> None:
    feats = universe_feats()
    now = datetime(2026, 12, 3, 18, 30, tzinfo=NY)
    runner.scan(
        now,
        broker(),
        tmp_path / "t",
        vps_root=tmp_path / "v",
        combined=tmp_path / "c",
        get=fred_get,
        feats=feats,
    )
    reg = scan.Regime(15.0, 16.0, 0.29, 17.0, 8.0, 2.0e9)
    hot = scan.Regime(18.5, 17.3, 0.65, 20.3, 27.7, 2.0e9)
    assert "VPS OFF (VIX pct, VRP), TPC full size" in breport.regime_line(hot, date(2026, 12, 4))
    text = breport.build(
        now,
        None,
        reg,
        None,
        runner.last_prices(feats),
        runner.betas_of(feats),
        tpc_root=tmp_path / "t",
        vps_root=tmp_path / "v",
        combined=tmp_path / "c",
        reports=tmp_path / "r",
        scan_day=LAST,
    )
    lines = text.splitlines()
    assert lines[0].startswith("PAPER BOOK day 1/60 (Thu Dec 03) | rules TPC-1 v1.1, VPS-1 v1.1")
    assert lines[1].startswith("Equity $10,000 (+0.0%)") and "open risk $0/500" in lines[1]
    assert "VPS ON, TPC full size" in lines[2] and lines[3].startswith("TPC-1: A ")
    assert any(x.startswith("VPS-1 (VPS-1 v1.1)") for x in lines)
    assert "Watch (next 5 sessions): NFP 2026-12-04" in text
    assert len(bstate.history(tmp_path / "c")) == 1
    second = breport.build(
        now,
        None,
        reg,
        None,
        {},
        {},
        tpc_root=tmp_path / "t",
        vps_root=tmp_path / "v",
        combined=tmp_path / "c",
        reports=tmp_path / "r",
        scan_day=LAST,
    )
    assert len(bstate.history(tmp_path / "c")) == 1
    assert (tmp_path / "r" / "latest.txt").read_text(encoding="utf-8") == second


def _orders(fake: Fake) -> list[dict[str, Any]]:
    return [p for m, u, p in fake.calls if m == "POST" and u.endswith("/v2/orders")]


@pytest.mark.parametrize(
    ("hh", "mm", "ss", "open_"),
    [(3, 59, 0, False), (4, 0, 0, True), (9, 25, 0, True), (9, 27, 59, True), (9, 28, 0, False)],
)
def test_opg_window_edges(hh: int, mm: int, ss: int, open_: bool) -> None:
    assert runner.opg_window_open(datetime(2026, 12, 4, hh, mm, ss, tzinfo=NY)) is open_


@pytest.mark.parametrize(
    "now",
    [
        datetime(2026, 12, 4, 9, 25, tzinfo=NY),
        datetime(2026, 7, 8, 9, 25, tzinfo=NY),
        datetime.fromisoformat("2026-12-04T14:25:00+00:00"),
        datetime.fromisoformat("2026-07-08T13:25:00+00:00"),
    ],
)
def test_opg_window_is_new_york_time_in_winter_and_summer(now: datetime) -> None:
    assert runner.opg_window_open(now)


@pytest.mark.parametrize(
    "now",
    [
        datetime(2026, 12, 4, 9, 29, tzinfo=NY),
        datetime(2026, 12, 4, 11, 0, tzinfo=NY),
        datetime(2026, 12, 4, 15, 0, tzinfo=NY),
        datetime(2026, 12, 4, 19, 5, tzinfo=NY),
        datetime(2026, 12, 5, 9, 25, tzinfo=NY),
        datetime(2026, 12, 25, 9, 25, tzinfo=NY),
    ],
)
def test_late_or_off_day_enter_skips_and_sends_nothing(tmp_path: Path, now: datetime) -> None:
    _taken_setup(tmp_path)
    fake = Fake()
    out = runner.enter(now, broker(False, fake), tmp_path)
    assert len(out) == 1 and out[0]["action"] == "skip" and "opg order window" in out[0]["reason"]
    assert fake.calls == [] and not (tmp_path / "trades.csv").exists()
    assert ledger.read_csv(tmp_path / "decisions.csv")[-1]["action"] == "skip"


def test_on_time_enter_sends_one_order_and_a_skipped_run_does_not_block_it(tmp_path: Path) -> None:
    _taken_setup(tmp_path)
    fake = Fake()
    b = broker(False, fake)
    assert runner.enter(datetime(2026, 12, 4, 19, 5, tzinfo=NY), b, tmp_path)[0]["action"] == "skip"
    out = runner.enter(datetime(2026, 12, 7, 9, 25, tzinfo=NY), b, tmp_path)
    assert [o["client_order_id"] for o in _orders(fake)] == ["TPC1-T-20261207-XLV-1"]
    assert out[0]["action"] == "entry"


def test_pending_sma5_exit_waits_for_the_next_window(tmp_path: Path) -> None:
    fake = Fake()
    fake.orders["o1"] = {"id": "o1", "status": "new"}
    tid = "TPC1-T-20261203-XLV-1"
    ledger.log_trade(
        {
            "trade_id": tid,
            "setup_id": "TPC1-S-20261202-XLV",
            "event": "exit_pending",
            "mode": "paper",
            "order_id": "o1",
            "symbol": "XLV",
            "shares": 9,
            "entry_ts": "2026-12-03T14:30:00Z",
            "entry_px": 101.0,
            "stop": 97.0,
            "target": 107.0,
        },
        tmp_path,
    )
    b = broker(False, fake)
    late = runner.enter(datetime(2026, 12, 4, 19, 5, tzinfo=NY), b, tmp_path)
    assert late[0]["action"] == "skip" and fake.calls == []
    assert [p["event"] for p in ledger.open_positions(tmp_path)] == ["exit_pending"]
    runner.enter(datetime(2026, 12, 7, 9, 25, tzinfo=NY), b, tmp_path)
    assert [o["client_order_id"] for o in _orders(fake)] == [f"{tid}-S"]


@pytest.mark.parametrize(
    ("ts", "day"),
    [
        ("2026-12-08T14:30:00Z", "2026-12-08"),
        ("2026-12-08T15:30:00Z", "2026-12-08"),
        ("2026-12-09T01:30:00Z", "2026-12-08"),
        ("2026-12-08T20:30:00-05:00", "2026-12-08"),
        ("2026-12-08T14:30:00.123456789Z", "2026-12-08"),
    ],
)
def test_fill_dates_are_new_york_dates(ts: str, day: str) -> None:
    from flow_signals.tpc1.calendar import ny_date

    assert ny_date(ts) == day


def test_fill_time_without_a_zone_is_refused() -> None:
    from flow_signals.tpc1.calendar import ny_date

    with pytest.raises(ValueError, match="time zone"):
        ny_date("2026-12-08T14:30:00")


def test_evening_fill_counts_its_new_york_day_for_the_time_stop(tmp_path: Path) -> None:
    fake = Fake()
    fake.orders["o1"] = {"id": "o1", "status": "new"}
    tid = "TPC1-T-20261208-XLV-1"
    ledger.log_trade(
        {
            "trade_id": tid,
            "setup_id": "TPC1-S-20261207-XLV",
            "event": "open",
            "mode": "paper",
            "order_id": "o1",
            "symbol": "XLV",
            "shares": 9,
            "entry_ts": "2026-12-09T01:30:00Z",
            "entry_px": 101.0,
            "stop": 97.0,
            "target": 107.0,
        },
        tmp_path,
    )
    assert runner.sessions_held("2026-12-08", date(2026, 12, 16)) == RULES["time_stop"]
    assert runner.sessions_held("2026-12-09", date(2026, 12, 16)) == RULES["time_stop"] - 1
    out = runner.manage(
        datetime(2026, 12, 16, 15, 56, tzinfo=NY),
        broker(False, fake),
        tmp_path,
        sleep=lambda s: None,
    )
    assert fake.orders["o1"]["status"] == "canceled"
    sells = [o["payload"] for o in fake.orders.values() if o.get("payload")]
    assert [s["client_order_id"] for s in sells] == [f"{tid}-T"] and out == [{"loud": tid}]


def _bar(t: str, px: float = 100.0) -> dict[str, Any]:
    return {"t": t, "o": px, "h": px + 1, "l": px - 1, "c": px, "v": 1000}


def test_daily_bars_on_a_normal_week_pass() -> None:
    from flow_signals.tpc1 import data

    rows = [_bar(f"2026-12-{d:02d}T05:00:00Z") for d in (7, 8, 9, 10, 11)]
    assert data.bars_frame(rows, date(2026, 12, 11))["date"].tolist()[0] == "2026-12-07"


@pytest.mark.parametrize("t", ["2026-12-07T02:00:00Z", "2026-12-25T05:00:00Z"])
def test_daily_bar_on_a_weekend_or_holiday_fails_closed(t: str) -> None:
    from flow_signals.tpc1 import data

    rows = [_bar("2026-12-04T05:00:00Z"), _bar(t)]
    with pytest.raises(ValueError, match="non-trading days"):
        data.bars_frame(rows, date(2026, 12, 31))
