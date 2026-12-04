"""Shared greeks module and VPS-1 v1.1 (vault note RB-18 tests 1-10, 12, 13). Offline."""

from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from flow_signals import bs
from flow_signals.data.alpaca import AlpacaKeys
from flow_signals.greeks import bsm, chain, gex, sqz, vol
from flow_signals.greeks.chain import Contract
from flow_signals.vps1 import broker as br
from flow_signals.vps1 import context as vctx
from flow_signals.vps1 import exits, ledger, runner
from flow_signals.vps1.gates import Market, gates, is_opex_thu_fri, opex_day
from flow_signals.vps1.rules import NY
from flow_signals.vps1.select import greek_limit_breaches, select, spread_greeks, strike_cap

NOW = datetime(2026, 11, 16, 10, 0, tzinfo=NY)


# ---------------------------------------------------------------- 1-3 BSM


def test_bsm_reference_values() -> None:
    s, k, t, r, q, v = 100.0, 100.0, 1.0, 0.05, 0.0, 0.20
    assert bsm.price(s, k, t, r, q, v, "C") == pytest.approx(10.4506, abs=1e-4)
    assert bsm.price(s, k, t, r, q, v, "P") == pytest.approx(5.5735, abs=1e-4)
    g = bsm.greeks(s, k, t, r, q, v, "C")
    assert g.delta == pytest.approx(0.6368, abs=1e-4)
    assert g.gamma == pytest.approx(0.01876, abs=1e-5)


def test_bsm_with_dividends_and_bs_gamma_carries_the_discount() -> None:
    s, k, t, r, q, v = 100.0, 95.0, 0.5, 0.04, 0.02, 0.25
    g = bsm.greeks(s, k, t, r, q, v, "P")
    assert bs.gamma(s, k, t, v, r, q) == pytest.approx(g.gamma, rel=1e-12)
    assert g.delta == pytest.approx(bs.call_delta(s, k, t, v, r, q) - math.exp(-q * t), rel=1e-12)


@pytest.mark.parametrize("q", [0.0, 0.015])
def test_put_call_parity_and_iv_round_trip(q: float) -> None:
    s, k, t, r, v = 670.0, 650.0, 12 / 365, 0.043, 0.18
    c, p = bsm.price(s, k, t, r, q, v, "C"), bsm.price(s, k, t, r, q, v, "P")
    assert c - p == pytest.approx(s * math.exp(-q * t) - k * math.exp(-r * t), abs=1e-8)
    iv = bsm.implied_vol(p, s, k, t, r, q, "P")
    assert iv is not None and bsm.price(s, k, t, r, q, iv, "P") == pytest.approx(p, abs=1e-9)
    assert bsm.implied_vol(0.0, s, k, t, r, q, "P") is None
    assert bsm.implied_vol(k, s, k, t, r, q, "P") is None  # above the no-arbitrage bound


def test_greeks_match_finite_differences() -> None:
    s, k, t, r, q, v = 670.0, 655.0, 11 / 365, 0.043, 0.012, 0.17
    g = bsm.greeks(s, k, t, r, q, v, "P")
    h, hv, ht = 0.01, 1e-4, 1e-6
    p = lambda S=s, T=t, V=v: bsm.price(S, k, T, r, q, V, "P")  # noqa: E731
    assert g.delta == pytest.approx((p(S=s + h) - p(S=s - h)) / (2 * h), abs=1e-6)
    assert g.gamma == pytest.approx((p(S=s + h) - 2 * p() + p(S=s - h)) / (h * h), rel=1e-3)
    assert g.vega == pytest.approx((p(V=v + hv) - p(V=v - hv)) / (2 * hv), rel=1e-5)
    assert g.theta == pytest.approx(-(p(T=t + ht) - p(T=t - ht)) / (2 * ht), rel=1e-3)


# ---------------------------------------------------------------- 4 chain quality


def _snap(bid: float, ask: float, ts: str, iv: float | None = None) -> dict[str, Any]:
    return {
        "latestQuote": {"bp": bid, "ap": ask, "t": ts},
        "impliedVolatility": iv,
        "greeks": {"delta": -0.15},
    }


def test_chain_quality_flags_exclude_contracts() -> None:
    fresh = "2026-11-16T14:55:00Z"  # 09:55 ET
    old = "2026-11-16T13:00:00Z"
    sym = "SPY261127P00655000"
    t = bsm.year_fraction(NOW, date(2026, 11, 27))
    fair = bsm.price(670.0, 655.0, t, 0.043, 0.012, 0.17, "P")
    cases = {
        "ok": _snap(round(fair - 0.02, 2), round(fair + 0.02, 2), fresh, 0.17),
        "bid0": _snap(0.0, 0.05, fresh),
        "crossed": _snap(1.2, 1.0, fresh),
        "wide": _snap(0.5, 1.0, fresh),
        "stale": _snap(round(fair - 0.02, 2), round(fair + 0.02, 2), old),
        "iv_gap": _snap(round(fair - 0.02, 2), round(fair + 0.02, 2), fresh, 0.25),
    }
    for name, snap in cases.items():
        c = chain.build({sym: snap}, 670.0, NOW, 0.043, 0.012)[0]
        if name == "ok":
            assert c.usable and c.iv == pytest.approx(0.17, abs=2e-3)
        else:
            assert not c.usable and name in c.flags, (name, c.flags)


def test_after_close_quotes_are_aged_against_the_close() -> None:
    evening = datetime(2026, 12, 4, 19, 0, tzinfo=NY)
    assert chain.reference_time(evening) == datetime(2026, 12, 4, 16, 0, tzinfo=NY)
    assert chain.reference_time(datetime(2026, 12, 6, 12, 0, tzinfo=NY)).date() == date(2026, 12, 4)


# ---------------------------------------------------------------- 5 and 8 vol inputs, no look-ahead


def test_fred_parse_last_before_and_vrp() -> None:
    text = (
        "observation_date,VIXCLS\n2026-11-12,15.1\n2026-11-13,.\n2026-11-14,16.0\n2026-11-16,30.0\n"
    )
    s = vol.parse_fred(text)
    assert list(s.index) == ["2026-11-12", "2026-11-14", "2026-11-16"]
    assert vol.last_before(s, "2026-11-16") == 16.0  # the same-day value is never used
    assert vol.fred("VIXCLS", get=lambda url: text) is not None
    assert vol.fred("VIXCLS", get=lambda url: (_ for _ in ()).throw(OSError("down"))) is None
    closes = pd.Series(100 * np.exp(np.cumsum(np.full(30, 0.01))))
    assert vol.realized_vol(closes, 20) == pytest.approx(0.0, abs=1e-9)
    assert vol.vrp(18.0, 11.5) == 6.5 and vol.vrp(None, 11.5) is None


def test_percentile_rank_window_and_shift_invariance() -> None:
    hist = pd.Series(np.arange(1.0, 301.0))
    assert vol.percentile_rank(hist, 300.0) == 1.0
    assert vol.percentile_rank(hist, 48.0) == 0.0  # window = last 252 values: 49..300
    future = pd.concat([hist, pd.Series([1e6])], ignore_index=True)
    s = pd.Series(
        hist.to_numpy(), index=[f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}" for i in range(300)]
    )
    s_future = pd.concat([s, pd.Series([1e6], index=["2099-01-01"])])
    assert vol.last_before(s, "2026-06-01") == vol.last_before(s_future, "2026-06-01")
    assert vol.percentile_rank(future.iloc[:-1], 150.0) == vol.percentile_rank(hist, 150.0)


def test_sqz_prior_gex_and_outage() -> None:
    text = "date,price,dix,gex\n2026-11-12,6700,0.45,1500000000\n2026-11-13,6710,0.44,-200000000\n"
    s = sqz.gex_series(get=lambda url: text)
    assert sqz.prior_gex(s, "2026-11-13") == 1.5e9 and sqz.prior_gex(s, "2026-11-14") == -2e8
    assert sqz.gex_series(get=lambda url: (_ for _ in ()).throw(OSError("down"))) is None


# ---------------------------------------------------------------- 7 GEX


def test_gex_sign_convention_flip_and_walls() -> None:
    t = 20 / 365
    calls = [gex.Leg(k, "C", 5000, 0.15, t) for k in (690, 700)]
    puts = [gex.Leg(k, "P", 8000, 0.15, t) for k in (640, 650)]
    assert gex.dollar_gamma(calls[0], 670, 0.04, 0.0) > 0
    assert gex.dollar_gamma(puts[0], 670, 0.04, 0.0) < 0
    prof = gex.profile(calls + puts, 670.0, 0.04, 0.0)
    assert prof.flip is not None and 650 < prof.flip < 690  # puts dominate below, calls above
    assert prof.put_wall in (650, 640) and prof.call_wall in (690, 700)
    assert gex.flip_level(calls, 670.0, 0.04, 0.0) is None  # all-call book never crosses zero


# ---------------------------------------------------------------- gates, OPEX, outages (13)


def mkt(**kw: Any) -> Market:
    base: dict[str, Any] = {
        "day": date(2026, 11, 16),
        "spot": 670.0,
        "r": 0.043,
        "q": 0.012,
        "vix": 15.0,
        "vix_pct": 0.3,
        "vix3m": 17.0,
        "rv20": 11.0,
        "gex": 1e9,
        "low20": 660.0,
        "atr14": 6.0,
        "prior_close": 669.0,
    }
    base.update(kw)
    return Market(**base)


def test_gates_pass_and_each_fails_closed() -> None:
    exp = date(2026, 11, 27)
    assert all(ok for _, ok, _ in gates(mkt(), exp))
    for kw, name in [
        ({"vix_pct": 0.6}, "vix_pct"),
        ({"rv20": 14.0}, "vrp"),
        ({"vix3m": 14.5}, "vix_ratio"),
        ({"gex": -1.0}, "gex"),
        ({"vix_pct": None}, "vix_pct"),
        ({"vix": None}, "vrp"),
        ({"gex": None}, "gex"),
    ]:
        failed = {n for n, ok, _ in gates(mkt(**kw), exp) if not ok}
        assert name in failed, (kw, failed)
    assert "events" in {
        n for n, ok, _ in gates(mkt(day=date(2026, 12, 7)), date(2026, 12, 18)) if not ok
    }


def test_opex_thursday_friday() -> None:
    assert opex_day(2026, 12) == date(2026, 12, 18)
    assert is_opex_thu_fri(date(2026, 12, 17)) and is_opex_thu_fri(date(2026, 12, 18))
    assert not is_opex_thu_fri(date(2026, 12, 14))
    failed = {n for n, ok, _ in gates(mkt(day=date(2026, 12, 17)), date(2026, 12, 29)) if not ok}
    assert "opex" in failed


def test_outages_fail_closed_in_context_build() -> None:
    class Down:
        def daily_bars(self, *a: Any) -> dict[str, Any]:
            return {}

        def latest_price(self, s: str) -> float:
            return 670.0

    def down(url: str) -> str:
        raise OSError("down")

    ctx = vctx.build(NOW, Down(), get=down, with_chain=False)  # type: ignore[arg-type]
    m = ctx.market
    assert m.vix is None and m.gex is None and m.low20 is None and m.r is None
    assert all(
        not ok
        for n, ok, _ in gates(m, date(2026, 11, 27))
        if n in ("vix_pct", "vrp", "vix_ratio", "gex")
    )
    assert any("unavailable" in n for n in m.notes)


# ---------------------------------------------------------------- 9 strike selection


def c(strike: float, delta: float, bid: float, ask: float, flags: tuple[str, ...] = ()) -> Contract:
    exp = date(2026, 11, 27)
    sym = f"SPY{exp:%y%m%d}P{int(strike * 1000):08d}"
    d = abs(delta)
    return Contract(
        sym,
        exp,
        strike,
        "P",
        bid,
        ask,
        None,
        None,
        delta,
        0.2,
        delta,
        0.13 * d,
        2 * d,
        -260 * d,
        flags,
    )


BOOK = [
    c(660, -0.20, 1.40, 1.46),
    c(658, -0.16, 1.10, 1.16),
    c(657, -0.15, 0.98, 1.04),
    c(656, -0.14, 0.88, 0.92),
    c(655, -0.12, 0.70, 0.76),
    c(654, -0.11, 0.62, 0.66),
    c(653, -0.105, 0.55, 0.59),
    c(652, -0.095, 0.50, 0.54),
    c(651, -0.09, 0.40, 0.44),
    c(650, -0.08, 0.33, 0.37),
]


def test_select_delta_band_and_long_two_below() -> None:
    sp, why, legs = select(BOOK, NOW.date(), 670.0, 660.0, None)
    assert why == "ok" and sp is not None and legs is not None
    assert sp.short.strike == 657 and sp.long.strike == 655 and sp.limits == (0.28,)


def test_select_cap_wall_and_skips() -> None:
    assert strike_cap(670.0, 660.0, 655.0) == 655.0  # wall within 5% below spot
    assert strike_cap(670.0, 660.0, 600.0) == 660.0  # wall too far: ignored
    sp, why, _ = select(BOOK, NOW.date(), 670.0, 660.0, 655.0)
    assert sp is not None and sp.short.strike == 655 and sp.long.strike == 653 and why != "ok"
    assert "< $0.25" in why  # 0.73 - 0.57 = 0.16
    sp2, why2, _ = select(BOOK, NOW.date(), 670.0, 652.0, None)
    assert sp2 is None and "(> -0.10)" in why2
    sp3, why3, _ = select(BOOK, NOW.date(), 670.0, None, None)
    assert sp3 is None and "fail closed" in why3
    flagged = [x if x.strike != 655 else c(655, -0.12, 0.70, 0.76, ("stale",)) for x in BOOK]
    sp4, why4, _ = select(flagged, NOW.date(), 670.0, 660.0, None)
    assert sp4 is None and "no unflagged put at 655.00" in why4


def test_greek_limits() -> None:
    short, long_ = BOOK[2], BOOK[4]
    g = spread_greeks(short, long_)
    assert g.delta_shares == pytest.approx(3.0) and g.theta_usd_per_day > 0
    assert greek_limit_breaches(g, []) == []
    assert any("net delta" in b for b in greek_limit_breaches(g, [g, g, g, g]))
    bad = spread_greeks(long_, short)
    assert any("theta" in b for b in greek_limit_breaches(bad, []))


# ---------------------------------------------------------------- 10 early close and attribution


POS = exits.OpenSpread(credit=0.30, expiry=date(2026, 11, 27), short_strike=655.0, entry_vix=15.0)
MID = datetime(2026, 11, 18, 12, 0, tzinfo=NY)


@pytest.mark.parametrize(
    ("cost", "delta", "kw", "want"),
    [
        (0.14, -0.10, {}, "take_profit_50pct"),
        (0.61, -0.20, {}, "stop_2x_credit"),
        (0.40, -0.36, {}, "short_delta_le_-0.35"),
        (0.40, -0.20, {"prior_close": 657.0}, "spy_close_below_short_plus_half_atr"),
        (0.40, -0.20, {"prior_close": 645.0}, "spy_close_below_short_plus_half_atr"),
        (0.40, -0.20, {"vix3m": 14.0}, "vix_ratio_ge_1.05"),
        (0.40, -0.20, {"vix": 19.6, "vix3m": 30.0}, "vix_up_30pct_since_entry"),
        (0.40, -0.20, {"gex": -5e8}, "gex_negative_at_loss"),
        (0.25, -0.20, {"gex": -5e8}, None),
        (0.25, -0.20, {}, None),
    ],
)
def test_early_close_rules(cost: float, delta: float, kw: dict[str, Any], want: str | None) -> None:
    assert exits.early_close(POS, cost, delta, mkt(**kw), MID) == want


def test_early_close_time_exit_first_and_unmarkable() -> None:
    late = datetime(2026, 11, 25, 15, 30, tzinfo=NY)
    assert exits.early_close(POS, None, None, mkt(), late) == "time_exit_1530_day_before_expiry"
    assert exits.early_close(POS, None, None, mkt(), MID) is None


def test_greek_attribution_sums_to_actual() -> None:
    prev = exits.Snap(670.0, 0.30, 3.0, -0.2, 1.1, -0.06, 0.17)
    cur = exits.Snap(665.0, 0.42, 4.0, -0.25, 1.0, -0.07, 0.19)
    a = exits.attribution(prev, cur, 1)
    assert a["actual"] == pytest.approx(-12.0)
    assert a["delta"] == pytest.approx(-15.0) and a["gamma"] == pytest.approx(-2.5)
    assert a["theta"] == pytest.approx(1.1) and a["vega"] == pytest.approx(-0.12)
    assert sum(a[k] for k in ("delta", "gamma", "theta", "vega", "residual")) == pytest.approx(
        a["actual"]
    )


# ---------------------------------------------------------------- 6 idempotence, run.json, 12 keys


class NoOrders:
    dry_run = True
    calls: list[Any] = []

    def option_snapshots(self, symbols: list[str]) -> dict[str, Any]:
        return {}


def test_same_day_reruns_give_identical_orders_and_frozen_run(tmp_path: Path) -> None:
    keys = AlpacaKeys("KEYID-must-not-leak", "SECRET-must-not-leak")
    b = br.PaperBroker(
        keys, dry_run=True, transport=lambda *a: (_ for _ in ()).throw(AssertionError("no network"))
    )
    build = lambda now, broker: vctx.Context(mkt(), BOOK)  # noqa: E731
    r1 = runner.entry(NOW, b, tmp_path, build_context=build)
    r2 = runner.entry(NOW, b, tmp_path, build_context=build)
    assert r1["order"] == r2["order"] and r1["order"]["client_order_id"] == "VPS1-20261116-1"
    run = json.loads((tmp_path / "run.json").read_text(encoding="utf-8"))
    assert run["rules_version"] == "VPS-1 v1.1" and len(run["rules_sha256"]) == 64
    text = runner.report(NOW, b, tmp_path, mkt())
    for f in tmp_path.rglob("*"):
        if f.is_file():
            body = f.read_text(encoding="utf-8")
            assert "must-not-leak" not in body, f
    assert "Regime: VIX 15.00" in text


def test_changed_rules_block_entries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert ledger.freeze_run(tmp_path) is None
    from flow_signals.vps1 import gates as gmod

    monkeypatch.setitem(gmod.V11, "vrp_min", 1.0)
    assert "frozen run.json" in (ledger.freeze_run(tmp_path) or "")


def test_dry_run_entry_with_real_context_builder_uses_only_reads(tmp_path: Path) -> None:
    calls: list[tuple[str, str]] = []
    exp = date(2026, 11, 27)
    t = bsm.year_fraction(NOW, exp)

    def quote(k: float) -> dict[str, Any]:
        p = bsm.price(670.0, k, t, 0.043, 0.012, 0.17, "P")
        return {
            "latestQuote": {
                "bp": round(p - 0.02, 2),
                "ap": round(p + 0.02, 2),
                "t": "2026-11-16T14:58:00Z",
            },
            "impliedVolatility": 0.17,
        }

    snaps = {f"SPY{exp:%y%m%d}P{int(k * 1000):08d}": quote(k) for k in range(630, 670)}
    days = pd.bdate_range("2026-09-01", "2026-11-13")

    def transport(method: str, url: str, headers: dict[str, str], body: bytes | None) -> Any:
        calls.append((method, url))
        if "/v2/stocks/bars" in url:
            return {
                "bars": {
                    "SPY": [
                        {
                            "t": f"{d:%Y-%m-%d}T05:00:00Z",
                            "o": 660 + i * 0.1,
                            "h": 662 + i * 0.1,
                            "l": 658 + i * 0.1,
                            "c": 661 + i * 0.1,
                        }
                        for i, d in enumerate(days)
                    ]
                }
            }
        if "/trades/latest" in url:
            return {"trade": {"p": 670.0}}
        if "/v2/options/contracts" in url:
            return {"option_contracts": [{"symbol": s, "open_interest": 1000} for s in snaps]}
        if "/v1beta1/options/snapshots/SPY" in url:
            return {"snapshots": snaps}
        raise AssertionError(url)

    fred = {
        "VIXCLS": "d,v\n"
        + "\n".join(
            f"{d:%Y-%m-%d},{14 + (i % 7)}"
            for i, d in enumerate(pd.bdate_range("2025-10-01", "2026-11-13"))
        )
        + "\n",
        "VXVCLS": "d,v\n2026-11-13,19.5\n",
        "DGS3MO": "d,v\n2026-11-13,4.3\n",
    }

    def get(url: str) -> str:
        if "squeezemetrics" in url:
            return "date,price,dix,gex\n2026-11-13,6700,0.45,1500000000\n"
        return fred[url.split("id=")[1]]

    b = br.PaperBroker(AlpacaKeys("k", "s"), dry_run=True, transport=transport)
    row = runner.entry(
        NOW, b, tmp_path, build_context=lambda now, broker: vctx.build(now, broker, get=get)
    )
    assert all(m == "GET" for m, _ in calls) and not any("/v2/orders" in u for _, u in calls)
    assert row["mode"] == "dry_run" and row["gates"]["vix_ratio"]["ok"]
    assert (
        row["short"]
        and row["short_delta_own"] is not None
        and -0.19 < row["short_delta_own"] < -0.09
    )
