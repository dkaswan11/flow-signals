"""VPS-1: strike selection, VIX gate, event skip, exits, paper-URL guard, dry run (offline)."""

from __future__ import annotations

import csv
import importlib.util
import io
import json
import urllib.error
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from flow_signals.data.alpaca import AlpacaKeys
from flow_signals.greeks.chain import Contract
from flow_signals.vps1 import broker as br
from flow_signals.vps1 import context as vctx
from flow_signals.vps1 import events, ledger, rules, runner
from flow_signals.vps1.gates import Market
from flow_signals.vps1.rules import NY, Put

KEYS = AlpacaKeys("test-key-id", "test-secret")
MON = datetime(2026, 11, 16, 10, 0, tzinfo=NY)  # a Monday with no FOMC/CPI in the next 14 days
TODAY = MON.date()


# ---------------------------------------------------------------- helpers


def occ(expiry: date, strike: float) -> str:
    return f"SPY{expiry:%y%m%d}P{int(round(strike * 1000)):08d}"


def chain(expiry: date, quotes: dict[float, tuple[float, float, float]]) -> list[Put]:
    return [Put(occ(expiry, k), expiry, k, b, a, d) for k, (b, a, d) in quotes.items()]


EXP = date(2026, 11, 27)  # 11 days after MON
GOOD = {  # strike: (bid, ask, delta)
    660.0: (1.40, 1.46, -0.20),
    658.0: (1.10, 1.16, -0.16),
    657.0: (0.98, 1.04, -0.15),
    656.0: (0.88, 0.92, -0.14),
    655.0: (0.70, 0.76, -0.12),
    654.0: (0.60, 0.66, -0.11),
}


def snapshots(puts: list[Put]) -> dict[str, Any]:
    return {
        p.symbol: {
            "latestQuote": {"bp": p.bid, "ap": p.ask, "t": "2026-11-16T15:00:00Z"},
            "greeks": {"delta": p.delta},
        }
        for p in puts
    }


class FakeAlpaca:
    """Records every call. Serves data for GETs on the data host and simulates paper orders."""

    def __init__(
        self,
        puts: list[Put],
        fill: bool = True,
        fill_on_cancel: bool = False,
        *,
        reject_replace: bool = False,
        cancel_fails: bool = False,
    ) -> None:
        self.puts, self.fill, self.calls = puts, fill, []
        self.fill_on_cancel = fill_on_cancel
        self.reject_replace = reject_replace
        self.cancel_fails = cancel_fails
        self.orders: dict[str, dict[str, Any]] = {}

    def __call__(self, method: str, url: str, headers: dict[str, str], body: bytes | None) -> Any:
        self.calls.append((method, url))
        assert headers["APCA-API-KEY-ID"] == "test-key-id"
        path = url.split("?", 1)[0]
        if "/trades/latest" in path:
            return {"trade": {"p": 670.0}}
        if "/v1beta1/options/snapshots/SPY" in path:
            return {"snapshots": snapshots(self.puts), "next_page_token": None}
        if path.endswith("/v1beta1/options/snapshots"):
            syms = url.split("symbols=", 1)[1].split("&")[0].replace("%2C", ",").split(",")
            return {"snapshots": {k: v for k, v in snapshots(self.puts).items() if k in syms}}
        if path.endswith("/v2/orders") and method == "POST":
            payload = json.loads(body or b"{}")
            self.orders["o1"] = {"id": "o1", "status": "new", "payload": payload}
            return self.orders["o1"]
        if "/v2/orders/" in path:
            o = self.orders["o1"]
            if method == "PATCH":
                if self.reject_replace:
                    raise urllib.error.HTTPError(
                        url,
                        422,
                        "Unprocessable Entity",
                        hdrs=None,
                        fp=io.BytesIO(
                            b'{"code":40310000,"message":"replace mleg order is disabled"}'
                        ),
                    )
                o["payload"]["limit_price"] = json.loads(body or b"{}")["limit_price"]
                return o
            if method == "DELETE":
                if self.cancel_fails:
                    raise urllib.error.HTTPError(
                        url,
                        422,
                        "Unprocessable Entity",
                        hdrs=None,
                        fp=io.BytesIO(
                            b'{"code":40310000,"message":"cancel mleg order is disabled"}'
                        ),
                    )
                if self.fill_on_cancel:
                    o.update(
                        status="filled",
                        filled_avg_price=o["payload"]["limit_price"],
                        filled_at="2026-11-16T15:10:00Z",
                    )
                    return {}
                o["status"] = "canceled"
                return {}
            if o["status"] in ("canceled", "filled") and method == "GET":
                return o
            if self.fill:
                o.update(
                    status="filled",
                    filled_avg_price=o["payload"]["limit_price"],
                    filled_at="2026-11-16T15:05:00Z",
                )
            return o
        raise AssertionError(f"unexpected call {method} {url}")


def vix_series(last_low: bool = True) -> pd.Series:
    days = pd.bdate_range("2025-10-01", "2026-11-13").strftime("%Y-%m-%d")
    vals = np.linspace(14, 26, len(days))
    vals[-1] = 13.0 if last_low else 30.0
    return pd.Series(vals, index=days)


def contracts_of(puts: list[Put]) -> list[Contract]:
    out = []
    for p in puts:
        ok = p.delta is not None and p.bid > 0 and p.ask >= p.bid
        d = abs(p.delta or 0.0)
        out.append(
            Contract(
                p.symbol,
                p.expiry,
                p.strike,
                "P",
                p.bid,
                p.ask,
                None,
                None,
                p.delta,
                iv=0.2 if ok else None,
                delta=p.delta if ok else None,
                gamma=0.13 * d if ok else None,
                vega=2.0 * d if ok else None,
                theta=-260.0 * d if ok else None,
                flags=() if ok else ("bid0",),
            )
        )
    return out


def market(day: date, **kw: Any) -> Market:
    base: dict[str, Any] = {
        "day": day,
        "spot": 670.0,
        "r": 0.043,
        "q": 0.012,
        "vix": 15.0,
        "vix_pct": 0.30,
        "vix3m": 17.0,
        "rv20": 11.0,
        "gex": 1.0e9,
        "low20": 660.0,
        "atr14": 6.0,
        "prior_close": 669.0,
    }
    base.update(kw)
    return Market(**base)


def ctx(fake: FakeAlpaca, **kw: Any) -> Any:
    def build(now: datetime, broker: br.PaperBroker) -> vctx.Context:
        return vctx.Context(market(now.astimezone(NY).date(), **kw), contracts_of(fake.puts))

    return build


# ---------------------------------------------------------------- events


def test_event_skip_fomc_and_cpi_and_fail_closed() -> None:
    assert events.event_skip_reason(date(2026, 12, 7), date(2026, 12, 18)) == (
        "event before expiry (FOMC 2026-12-08, FOMC 2026-12-09, CPI 2026-12-10)"
    )
    assert events.event_skip_reason(TODAY, EXP) is None
    assert "FOMC 2027-01-26" in events.event_skip_reason(date(2027, 1, 18), date(2027, 1, 29))
    assert "fail closed" in events.event_skip_reason(date(2027, 12, 6), date(2027, 12, 17))


# ---------------------------------------------------------------- VIX gate


def test_vix_gate_threshold_and_prior_close_only() -> None:
    assert rules.vix_gate(0.50)[0] and not rules.vix_gate(0.51)[0]
    assert not rules.vix_gate(float("nan"))[0]
    from flow_signals.paper_vrp import prior_vix_pct

    low, high = vix_series(True), vix_series(False)
    assert prior_vix_pct(low, TODAY.isoformat()) <= 0.5 < prior_vix_pct(high, TODAY.isoformat())
    # A value dated on the entry day itself is never used.
    spiked = pd.concat([low, pd.Series([99.0], index=[TODAY.isoformat()])])
    assert prior_vix_pct(spiked, TODAY.isoformat()) == prior_vix_pct(low, TODAY.isoformat())


# ---------------------------------------------------------------- strike selection


def test_pick_expiry_window_and_ties() -> None:
    exps = {date(2026, 11, 25), date(2026, 11, 27), date(2026, 11, 29), date(2026, 12, 1)}
    assert rules.pick_expiry(exps, TODAY) == date(2026, 11, 27)  # 11 and 13 DTE tie -> earlier
    assert rules.pick_expiry({date(2026, 11, 25), date(2026, 12, 1)}, TODAY) is None  # 9 and 15


def test_pick_spread_delta_width_credit_and_limits() -> None:
    sp, why = rules.pick_spread(chain(EXP, GOOD), TODAY)
    assert why == "ok" and sp is not None
    assert sp.short.strike == 657.0 and sp.long.strike == 655.0
    assert sp.credit_mid == pytest.approx(1.01 - 0.73)
    assert sp.limits == (0.28,)  # 0.28 - 0.05 = 0.23 < 0.25: no second price
    rich = dict(GOOD) | {655.0: (0.50, 0.56, -0.12)}
    sp2, _ = rules.pick_spread(chain(EXP, rich), TODAY)
    assert sp2 is not None and sp2.limits == (0.48, 0.43)


def test_pick_spread_skips() -> None:
    thin = dict(GOOD) | {655.0: (0.85, 0.89, -0.12)}  # credit 0.14
    cand, why = rules.pick_spread(chain(EXP, thin), TODAY)
    assert "< $0.25" in why and cand is not None and cand.limits == ()
    assert cand.short.strike == 657.0 and cand.long.strike == 655.0  # legs still recorded
    gap = {k: v for k, v in GOOD.items() if k != 655.0}
    assert "no quoted put at 655.00" in rules.pick_spread(chain(EXP, gap), TODAY)[1]
    far = chain(date(2026, 12, 4), GOOD)  # 18 DTE
    assert rules.pick_spread(far, TODAY)[1] == "no SPY expiry 10-14 days out"
    nodelta = [Put(p.symbol, p.expiry, p.strike, p.bid, p.ask, None) for p in chain(EXP, GOOD)]
    assert "no quoted puts with delta" in rules.pick_spread(nodelta, TODAY)[1]


def test_occ_parse_and_order_payloads() -> None:
    assert rules.parse_occ("SPY261218P00600000") == ("SPY", date(2026, 12, 18), "P", 600.0)
    sp, _ = rules.pick_spread(chain(EXP, GOOD), TODAY)
    assert sp is not None
    o = rules.open_order(sp, 0.28)
    assert o["order_class"] == "mleg" and o["limit_price"] == "-0.28" and o["qty"] == "1"
    assert [leg["position_intent"] for leg in o["legs"]] == ["sell_to_open", "buy_to_open"]
    c = rules.close_order(sp.short.symbol, sp.long.symbol, 0.15, 1)
    assert c["limit_price"] == "0.15"
    assert [leg["position_intent"] for leg in c["legs"]] == ["buy_to_close", "sell_to_close"]


# ---------------------------------------------------------------- exits and limits


def test_exit_rules() -> None:
    fri = date(2026, 11, 27)  # Friday expiry -> time exit Thursday? Thanksgiving: Wednesday
    t = datetime(2026, 11, 20, 12, 0, tzinfo=NY)
    assert rules.exit_reason(0.40, 0.20, t, fri) == "take_profit_50pct"
    assert rules.exit_reason(0.40, 0.80, t, fri) == "stop_2x_credit"
    assert rules.exit_reason(0.40, 0.30, t, fri) is None
    assert rules.last_trading_day_before(fri) == date(2026, 11, 25)  # 11-26 is Thanksgiving
    assert rules.exit_reason(0.40, 0.30, datetime(2026, 11, 25, 15, 29, tzinfo=NY), fri) is None
    assert rules.exit_reason(0.40, 0.30, datetime(2026, 11, 25, 15, 30, tzinfo=NY), fri) == (
        "time_exit_1530_day_before_expiry"
    )
    mon = date(2026, 11, 30)
    assert rules.last_trading_day_before(mon) == date(2026, 11, 27)


def test_entry_blockers() -> None:
    assert rules.entry_blockers(MON, 0, 0.0, False) is None
    assert "kill switch" in rules.entry_blockers(MON, 0, 0.0, True)
    assert "pilot stopped" in rules.entry_blockers(MON, 0, -150.0, False)
    assert "max open" in rules.entry_blockers(MON, 2, 0.0, False)
    tue = datetime(2026, 11, 17, 10, 0, tzinfo=NY)
    assert "not an entry day" in rules.entry_blockers(tue, 0, 0.0, False)
    assert rules.entry_blockers(tue, 0, 0.0, False, any_day=True) is None


# ---------------------------------------------------------------- paper-URL guard


@pytest.mark.parametrize(
    "url",
    [
        "https://api.alpaca.markets/v2/orders",
        "http://paper-api.alpaca.markets/v2/orders",
        "https://paper-api.alpaca.markets.evil.com/v2/orders",
        "https://broker-api.alpaca.markets/v2/orders",
        "https://data.alpaca.markets/v2/orders",
    ],
)
def test_paper_url_guard_fails_closed(url: str) -> None:
    with pytest.raises(br.LiveEndpointRefused):
        br.assert_paper_url(url)


def test_paper_url_guard_allows_paper_and_data() -> None:
    assert br.PAPER_BASE == "https://paper-api.alpaca.markets"
    br.assert_paper_url("https://paper-api.alpaca.markets/v2/orders")
    br.assert_paper_url("https://data.alpaca.markets/v1beta1/options/snapshots/SPY")


def test_live_base_cannot_be_used_even_if_patched(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(br, "PAPER_BASE", "https://api.alpaca.markets")
    fake = FakeAlpaca(chain(EXP, GOOD))
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    with pytest.raises(br.LiveEndpointRefused):
        b.submit_order({"x": 1})
    assert fake.calls == []


# ---------------------------------------------------------------- dry run never orders


def test_dry_run_broker_refuses_every_order_endpoint() -> None:
    fake = FakeAlpaca(chain(EXP, GOOD))
    b = br.PaperBroker(KEYS, dry_run=True, transport=fake)
    for call in (
        lambda: b.submit_order({}),
        lambda: b.get_order("o1"),
        lambda: b.replace_order("o1", "-0.30"),
        lambda: b.cancel_order("o1"),
    ):
        with pytest.raises(br.DryRunViolation):
            call()
    assert fake.calls == []  # refused before any network call


def test_dry_run_entry_places_nothing_and_logs_decision(tmp_path: Path) -> None:
    fake = FakeAlpaca(chain(EXP, GOOD))
    b = br.PaperBroker(KEYS, dry_run=True, transport=fake)
    row = runner.entry(MON, b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)
    assert row["action"] == "would_place" and row["mode"] == "dry_run"
    assert row["short"] == occ(EXP, 657.0) and row["long"] == occ(EXP, 655.0)
    assert row["order"]["limit_price"] == "-0.28"
    assert all(m == "GET" and "data.alpaca.markets" in u for m, u in fake.calls)
    assert not any("/v2/orders" in u for _, u in fake.calls)
    assert not (tmp_path / "trades.csv").exists()
    assert ledger.decisions(tmp_path)[0]["action"] == "would_place"


def test_dry_run_skip_reasons_are_logged(tmp_path: Path) -> None:
    fake = FakeAlpaca(chain(EXP, GOOD))
    b = br.PaperBroker(KEYS, dry_run=True, transport=fake)
    row = runner.entry(
        MON, b, tmp_path, build_context=ctx(fake, vix_pct=0.65), sleep=lambda s: None
    )
    assert row["action"] == "skip" and "VIX pct 0.65" in row["reason"]
    dec = datetime(2026, 12, 7, 10, 0, tzinfo=NY)
    exp = date(2026, 12, 18)
    fake2 = FakeAlpaca(chain(exp, GOOD))
    b2 = br.PaperBroker(KEYS, dry_run=True, transport=fake2)
    row2 = runner.entry(dec, b2, tmp_path, build_context=ctx(fake2), sleep=lambda s: None)
    assert row2["action"] == "skip" and "FOMC 2026-12-08" in row2["reason"]
    diag = runner.entry(
        dec, b2, tmp_path, build_context=ctx(fake2), ignore_events=True, sleep=lambda s: None
    )
    assert diag["action"] == "would_place" and "[diagnostic" in diag["reason"]
    with pytest.raises(ValueError):
        runner.entry(
            dec,
            br.PaperBroker(KEYS, dry_run=False, transport=fake2),
            tmp_path,
            ignore_events=True,
            build_context=ctx(fake2),
        )


# ---------------------------------------------------------------- paper mode (fake broker)


def test_paper_entry_fills_and_logs_trade_then_manage_takes_profit(tmp_path: Path) -> None:
    fake = FakeAlpaca(chain(EXP, GOOD))
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    row = runner.entry(MON, b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)
    assert row["action"] == "placed"
    t = ledger.trades(tmp_path)
    assert t[0]["trade_id"] == "VPS1-20261116-1" and t[0]["event"] == "open"
    assert float(t[0]["credit"]) == 0.28
    # The spread decays: 657 bid/ask 0.30/0.34, 655 0.20/0.22 -> close cost 0.11 <= 0.14.
    fake.puts = chain(EXP, GOOD | {657.0: (0.30, 0.34, -0.06), 655.0: (0.20, 0.22, -0.04)})
    out = runner.manage(datetime(2026, 11, 18, 12, 0, tzinfo=NY), b, tmp_path, sleep=lambda s: None)
    assert out[0]["reason"] == "take_profit_50pct" and out[0]["filled"]
    close = ledger.trades(tmp_path)[-1]
    assert close["event"] == "close" and float(close["pnl"]) == pytest.approx((0.28 - 0.11) * 100)
    assert ledger.open_trades(tmp_path) == []


def test_paper_entry_unfilled_reprices_once_then_cancels(tmp_path: Path) -> None:
    rich = dict(GOOD) | {655.0: (0.50, 0.56, -0.12)}
    fake = FakeAlpaca(chain(EXP, rich), fill=False)
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    row = runner.entry(MON, b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)
    assert row["action"] == "skip" and "not filled" in row["reason"]
    methods = [m for m, u in fake.calls if "/v2/orders" in u]
    assert methods == ["POST", "GET", "PATCH", "GET", "DELETE", "GET"]
    assert fake.orders["o1"]["payload"]["limit_price"] == "-0.43"
    assert ledger.trades(tmp_path) == []


def test_replace_rejected_cancels_and_logs_skip(tmp_path: Path) -> None:
    rich = dict(GOOD) | {655.0: (0.50, 0.56, -0.12)}
    fake = FakeAlpaca(chain(EXP, rich), fill=False, reject_replace=True)
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    row = runner.entry(MON, b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)
    assert row["action"] == "skip"
    assert "replace rejected" in row["reason"] and "working order canceled" in row["reason"]
    methods = [m for m, u in fake.calls if "/v2/orders" in u]
    assert methods == ["POST", "GET", "PATCH", "DELETE", "GET"]
    assert fake.orders["o1"]["status"] == "canceled"
    assert ledger.trades(tmp_path) == []
    assert ledger.decisions(tmp_path)[-1]["action"] == "skip"


def test_replace_rejected_cancel_failed_logs_and_raises(tmp_path: Path) -> None:
    rich = dict(GOOD) | {655.0: (0.50, 0.56, -0.12)}
    fake = FakeAlpaca(chain(EXP, rich), fill=False, reject_replace=True, cancel_fails=True)
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    with pytest.raises(runner.OrderStateUnresolved, match="cancel failed"):
        runner.entry(MON, b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)
    last = ledger.decisions(tmp_path)[-1]
    assert last["action"] == "error" and last["reason"].startswith("LOUD:")
    assert "replace rejected" in last["reason"]
    assert ledger.trades(tmp_path) == []
    assert fake.orders["o1"]["status"] == "new"
    methods = [m for m, u in fake.calls if "/v2/orders" in u]
    assert methods[:4] == ["POST", "GET", "PATCH", "DELETE"]
    assert methods[4:] == ["GET"] * runner.CANCEL_CONFIRM_READS


# ---------------------------------------------------------------- ledger and report


def test_ledger_append_only_atomic_and_ids(tmp_path: Path) -> None:
    ledger.log_trade({"trade_id": "VPS1-20261116-1", "event": "open", "credit": 0.3}, tmp_path)
    ledger.log_trade({"trade_id": "VPS1-20261116-1", "event": "close", "pnl": 12.5}, tmp_path)
    rows = ledger.trades(tmp_path)
    assert [r["event"] for r in rows] == ["open", "close"] and ledger.realized_pnl(tmp_path) == 12.5
    assert ledger.next_trade_id(date(2026, 11, 16), tmp_path) == "VPS1-20261116-2"
    assert not list(tmp_path.glob("*.tmp"))
    bad = tmp_path / "decisions_v11.csv"
    bad.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError):
        ledger.log_decision({"ts": "x"}, tmp_path)
    with (tmp_path / "trades.csv").open(encoding="utf-8") as fh:
        assert next(csv.reader(fh)) == list(ledger.TRADE_COLS)


def test_report_writes_dated_and_latest(tmp_path: Path) -> None:
    fake = FakeAlpaca(chain(EXP, GOOD))
    b = br.PaperBroker(KEYS, dry_run=True, transport=fake)
    runner.entry(MON, b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)
    text = runner.report(datetime(2026, 11, 17, 7, 45, tzinfo=NY), b, tmp_path)
    assert (
        "DRY RUN" in text and "would_place" in text and "Next VPS-1 entry check: 2026-11-23" in text
    )
    assert (tmp_path / "reports" / "2026-11-17.txt").read_text(encoding="utf-8") == text
    assert (tmp_path / "reports" / "latest.txt").exists()
    assert "test-secret" not in text and "test-key-id" not in text


def test_cli_paper_orders_need_the_approval_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = Path(__file__).parents[1] / "scripts" / "vps1.py"
    spec = importlib.util.spec_from_file_location("vps1_cli", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def no_keys(*_a: Any) -> None:
        raise AssertionError("keys must not even be loaded")

    monkeypatch.setattr(mod, "load_keys", no_keys)
    assert mod.main(["enter", "--paper-orders", "--root", str(tmp_path)]) == 3
    (tmp_path / "PAPER_ORDERS_APPROVED").write_text("x", encoding="utf-8")
    assert mod.main(["enter", "--paper-orders", "--any-day", "--root", str(tmp_path)]) == 3


def test_keys_never_in_repr() -> None:
    b = br.PaperBroker(KEYS, dry_run=True, transport=FakeAlpaca([]))
    assert "test-secret" not in repr(KEYS) and "test-secret" not in repr(b.__dict__.get("_keys"))
    assert datetime.now(UTC).tzinfo is not None


def test_thin_credit_skip_still_records_legs_and_checks_events(tmp_path: Path) -> None:
    thin = dict(GOOD) | {655.0: (0.85, 0.89, -0.12)}
    dec = datetime(2026, 12, 7, 10, 0, tzinfo=NY)
    fake = FakeAlpaca(chain(date(2026, 12, 18), thin))
    b = br.PaperBroker(KEYS, dry_run=True, transport=fake)
    row = runner.entry(dec, b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)
    assert row["action"] == "skip" and row["order"] == ""
    assert "< $0.25" in row["reason"] and "FOMC 2026-12-08" in row["reason"]
    assert row["short"] == occ(date(2026, 12, 18), 657.0) and row["expiry"] == "2026-12-18"


# ---------------------------------------- unmarkable quotes, cancel race, market hours


def _open_position(tmp_path: Path) -> FakeAlpaca:
    """Open one paper spread (657/655, credit 0.28) through the fake broker."""

    fake = FakeAlpaca(chain(EXP, GOOD))
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    assert (
        runner.entry(MON, b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)["action"]
        == "placed"
    )
    return fake


def test_race_fill_at_cancel_is_recorded_as_filled(tmp_path: Path) -> None:
    rich = dict(GOOD) | {655.0: (0.50, 0.56, -0.12)}
    fake = FakeAlpaca(chain(EXP, rich), fill=False, fill_on_cancel=True)
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    row = runner.entry(MON, b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)
    assert row["action"] == "placed"
    t = ledger.trades(tmp_path)
    assert len(t) == 1 and t[0]["event"] == "open" and float(t[0]["credit"]) == 0.43


def test_unresolved_order_state_fails_loudly(tmp_path: Path) -> None:
    rich = dict(GOOD) | {655.0: (0.50, 0.56, -0.12)}
    fake = FakeAlpaca(chain(EXP, rich), fill=False)
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    real_cancel = b.cancel_order
    b.cancel_order = lambda oid: (
        real_cancel(oid),
        fake.orders[oid].update(status="pending_cancel"),
    )
    with pytest.raises(runner.OrderStateUnresolved):
        runner.entry(MON, b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)


def test_missing_snapshot_is_unmarkable_no_false_take_profit(tmp_path: Path) -> None:
    fake = _open_position(tmp_path)
    fake.puts = [p for p in chain(EXP, GOOD) if p.strike != 655.0]
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    before = len([c for c in fake.calls if "/v2/orders" in c[1]])
    out = runner.manage(datetime(2026, 11, 18, 12, 0, tzinfo=NY), b, tmp_path, sleep=lambda s: None)
    assert out == []
    assert len([c for c in fake.calls if "/v2/orders" in c[1]]) == before
    marks = runner.open_marks(b, tmp_path)
    assert marks[0]["cost_mid"] is None and marks[0]["unrealized"] is None
    text = runner.report(datetime(2026, 11, 18, 7, 45, tzinfo=NY), b, tmp_path)
    assert "mark unavailable" in text and "open $0.00" in text


def test_zero_bid_is_unmarkable_and_excluded_from_pilot_total(tmp_path: Path) -> None:
    fake = _open_position(tmp_path)
    fake.puts = chain(EXP, GOOD | {657.0: (0.0, 0.05, -0.02), 655.0: (0.0, 0.02, -0.01)})
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    out = runner.manage(datetime(2026, 11, 18, 12, 0, tzinfo=NY), b, tmp_path, sleep=lambda s: None)
    assert out == []  # the old code would have seen mid 0.025 - 0.01 and sent a $0.02 close
    assert runner._known_unrealized(runner.open_marks(b, tmp_path)) == 0.0


def test_time_exit_still_fires_when_unmarkable(tmp_path: Path) -> None:
    fake = _open_position(tmp_path)
    fake.puts = chain(EXP, GOOD | {655.0: (0.0, 0.10, -0.05)})
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    t = datetime(2026, 11, 25, 15, 31, tzinfo=NY)  # Wed before the Friday expiry (Thanksgiving)
    out = runner.manage(t, b, tmp_path, sleep=lambda s: None)
    assert out[0]["reason"] == "time_exit_1530_day_before_expiry" and out[0]["filled"]
    assert out[0]["prices"][0] == 1.04  # short ask 1.04 - long bid 0 (long counted at 0)
    close = ledger.trades(tmp_path)[-1]
    assert close["event"] == "close" and close["exit_reason"].startswith("time_exit")


def test_time_exit_without_any_short_quote_logs_loudly_and_sends_nothing(tmp_path: Path) -> None:
    fake = _open_position(tmp_path)
    fake.puts = [p for p in chain(EXP, GOOD) if p.strike != 657.0]
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    before = len([c for c in fake.calls if "/v2/orders" in c[1]])
    out = runner.manage(
        datetime(2026, 11, 25, 15, 31, tzinfo=NY), b, tmp_path, sleep=lambda s: None
    )
    assert out[0]["unpriceable"]
    assert len([c for c in fake.calls if "/v2/orders" in c[1]]) == before
    last = ledger.decisions(tmp_path)[-1]
    assert last["action"] == "close_unpriceable" and last["reason"].startswith("LOUD:")


@pytest.mark.parametrize(
    "when",
    [
        datetime(2026, 11, 18, 9, 34, tzinfo=NY),
        datetime(2026, 11, 18, 15, 56, tzinfo=NY),
        datetime(2026, 11, 26, 12, 0, tzinfo=NY),  # Thanksgiving
        datetime(2026, 11, 21, 12, 0, tzinfo=NY),  # Saturday
    ],
)
def test_manage_sends_nothing_outside_market_hours(tmp_path: Path, when: datetime) -> None:
    fake = _open_position(tmp_path)
    fake.puts = chain(EXP, GOOD | {657.0: (0.30, 0.34, -0.06), 655.0: (0.20, 0.22, -0.04)})
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    before = len(fake.calls)
    out = runner.manage(when, b, tmp_path, sleep=lambda s: None)
    assert "outside regular market hours" in out[0]["skipped"]
    assert len(fake.calls) == before


def test_exit_reason_with_no_mark_only_judges_time() -> None:
    fri = date(2026, 11, 27)
    assert rules.exit_reason(0.40, None, datetime(2026, 11, 20, 12, 0, tzinfo=NY), fri) is None
    assert rules.exit_reason(0.40, None, datetime(2026, 11, 25, 15, 30, tzinfo=NY), fri) == (
        "time_exit_1530_day_before_expiry"
    )


def _at(hh: int, mm: int, ss: int = 0, day: date = date(2026, 11, 16)) -> datetime:
    return datetime(day.year, day.month, day.day, hh, mm, ss, tzinfo=NY)


def _order_calls(fake: FakeAlpaca) -> list[tuple[str, str]]:
    return [(m, u) for m, u in fake.calls if "/v2/orders" in u]


@pytest.mark.parametrize(("hh", "mm", "placed"), [(9, 34, False), (9, 35, True), (15, 30, False)])
def test_paper_entry_window_edges(tmp_path: Path, hh: int, mm: int, placed: bool) -> None:
    fake = FakeAlpaca(chain(EXP, GOOD))
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    row = runner.entry(_at(hh, mm), b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)
    if placed:
        assert row["action"] == "placed"
    else:
        assert (
            row["action"] == "skip" and "outside the entry window (09:35-15:30 ET)" in row["reason"]
        )
        assert _order_calls(fake) == [] and ledger.trades(tmp_path) == []


@pytest.mark.parametrize(("hh", "mm"), [(16, 30), (19, 0)])
def test_late_monday_entry_skips_with_no_order_calls(tmp_path: Path, hh: int, mm: int) -> None:
    fake = FakeAlpaca(chain(EXP, GOOD))
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    row = runner.entry(_at(hh, mm), b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)
    assert row["action"] == "skip" and "outside the entry window" in row["reason"]
    assert _order_calls(fake) == [] and ledger.decisions(tmp_path)[-1]["action"] == "skip"


def test_second_monday_run_after_an_entry_skips(tmp_path: Path) -> None:
    fake = FakeAlpaca(chain(EXP, GOOD))
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    first = runner.entry(_at(10, 0), b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)
    assert first["action"] == "placed"
    before = len(_order_calls(fake))
    again = runner.entry(_at(12, 0), b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)
    assert again["action"] == "skip"
    assert "already opened this Monday (VPS1-20261116-1)" in again["reason"]
    assert len(_order_calls(fake)) == before and len(ledger.trades(tmp_path)) == 1


def test_early_close_monday_window_ends_at_1230(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rules, "is_half_day", lambda s: s == "2026-11-16")
    fake = FakeAlpaca(chain(EXP, GOOD))
    b = br.PaperBroker(KEYS, dry_run=False, transport=fake)
    row = runner.entry(_at(12, 45), b, tmp_path, build_context=ctx(fake), sleep=lambda s: None)
    assert row["action"] == "skip" and "(09:35-12:30 ET)" in row["reason"]
    assert _order_calls(fake) == []


def test_any_day_diagnostic_does_not_bypass_the_window() -> None:
    late_tuesday = _at(19, 0, day=date(2026, 11, 17))
    assert "outside the entry window" in rules.entry_blockers(
        late_tuesday, 0, 0.0, False, any_day=True
    )
    assert (
        rules.entry_blockers(_at(10, 0, day=date(2026, 11, 17)), 0, 0.0, False, any_day=True)
        is None
    )


class _Bars:
    def __init__(self, stamps: list[str]) -> None:
        self.rows = [{"t": t, "o": 600.0, "h": 601.0, "l": 599.0, "c": 600.5} for t in stamps]

    def daily_bars(self, *a: Any) -> dict[str, Any]:
        return {"SPY": self.rows}


def test_spy_daily_accepts_a_normal_week() -> None:
    week = [f"2026-12-{d:02d}T05:00:00Z" for d in (7, 8, 9, 10, 11)]
    frame = vctx.spy_daily(_Bars(week), datetime(2026, 12, 14, 10, 0, tzinfo=NY))  # type: ignore[arg-type]
    assert frame["date"].tolist() == [f"2026-12-{d:02d}" for d in (7, 8, 9, 10, 11)]


@pytest.mark.parametrize("bad", ["2026-12-07T02:00:00Z", "2026-12-25T05:00:00Z"])
def test_spy_daily_fails_closed_on_a_weekend_or_holiday_bar(bad: str) -> None:
    stamps = ["2026-12-04T05:00:00Z", bad]
    with pytest.raises(ValueError, match="non-trading days"):
        vctx.spy_daily(_Bars(stamps), datetime(2026, 12, 28, 10, 0, tzinfo=NY))  # type: ignore[arg-type]


class _Record:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, Any]] = []

    def __call__(self, method: str, url: str, headers: dict[str, str], body: bytes | None) -> Any:
        self.sent.append((method, url, json.loads(body) if body else None))
        return {"id": "o1", "status": "new"}


def _order_payloads() -> list[dict[str, Any]]:
    from flow_signals.tpc1 import runner as truner

    exp = date(2026, 12, 18)
    short = Put(occ(exp, 655.0), exp, 655.0, 1.00, 1.05, -0.15)
    long_ = Put(occ(exp, 653.0), exp, 653.0, 0.70, 0.75, -0.11)
    spread = rules.Spread(short, long_, 0.30, (0.30, 0.25))
    sell = truner.entry_order("XLV", 9, "TPC1-T-20261208-XLV-1-T", "sell")
    sell["time_in_force"] = "day"
    return [
        rules.open_order(spread, 0.30),
        rules.close_order(short.symbol, long_.symbol, 0.15, 1),
        truner.entry_order("XLV", 9, "TPC1-T-20261208-XLV-1"),
        truner.exit_oco("XLV", 9, 97.0, 107.0, "TPC1-T-20261208-XLV-1-X"),
        sell,
    ]


def test_no_order_builder_sets_extended_hours() -> None:
    for p in _order_payloads():
        assert not p.get("extended_hours")
    rec = _Record()
    b = br.PaperBroker(KEYS, dry_run=False, transport=rec)
    for p in _order_payloads():
        b.submit_order(p)
    b.replace_order("o1", "-0.25")
    assert len(rec.sent) == 6
    assert all(not (body or {}).get("extended_hours") for _, _, body in rec.sent)


@pytest.mark.parametrize("flag", [True, "true", 1])
def test_submit_with_extended_hours_raises_and_sends_nothing(flag: Any) -> None:
    rec = _Record()
    b = br.PaperBroker(KEYS, dry_run=False, transport=rec)
    with pytest.raises(br.ExtendedHoursRefused):
        b.submit_order({**_order_payloads()[2], "extended_hours": flag})
    assert rec.sent == [] and b.calls == []
