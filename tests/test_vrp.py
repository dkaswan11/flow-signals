import pandas as pd
import pytest

from flow_signals.preregister import VRP_FLY
from flow_signals.studies.vrp import Leg, _weeks, build_fly, settle_price, split, weekly

RULE = dict(VRP_FLY)


def _chain(expiry: str = "2024-03-28") -> pd.DataFrame:
    rows = []
    quotes = {  # strike: (call bid, call ask, put bid, put ask), from DoltHub 2024-03-15
        500.0: (12.52, 12.63, 1.56, 1.58),
        510.0: (5.32, 5.35, 4.39, 4.42),
        520.0: (1.32, 1.34, 10.65, 10.78),
    }
    for k, (cb, ca, pb, pa) in quotes.items():
        rows.append({"expiration": expiry, "strike": k, "call_put": "Call", "bid": cb, "ask": ca})
        rows.append({"expiration": expiry, "strike": k, "call_put": "Put", "bid": pb, "ask": pa})
    return pd.DataFrame(rows)


def test_short_fills_at_bid_long_at_ask_and_mid_at_zero_cost() -> None:
    short = Leg(510.0, "C", -1, 5.32, 5.35)
    long_ = Leg(520.0, "C", +1, 1.32, 1.34)
    assert short.fill(1.0) == pytest.approx(-5.32)
    assert long_.fill(1.0) == pytest.approx(1.34)
    assert short.fill(0.0) == pytest.approx(-5.335)


def test_fly_legs_and_credit_match_hand_calculation() -> None:
    fly = build_fly("2024-03-15", 509.8, _chain(), RULE)
    assert fly is not None
    strikes = sorted((leg.strike, leg.call_put, leg.side) for leg in fly.legs)
    assert strikes == [(500.0, "P", 1), (510.0, "C", -1), (510.0, "P", -1), (520.0, "C", 1)]
    assert fly.credit(1.0) == pytest.approx(5.32 + 4.39 - 1.34 - 1.58)


def test_pnl_at_pin_and_beyond_the_wing() -> None:
    fly = build_fly("2024-03-15", 509.8, _chain(), RULE)
    credit = 5.32 + 4.39 - 1.34 - 1.58
    # Pinned at 510: nothing in the money, keep the credit, pay 4 opening commissions.
    assert fly.pnl(510.0, 1.0, RULE) == pytest.approx(credit * 100 - 4 * 0.65)
    # 530: short call -20, long call +10, two ITM legs to close.
    expect = (credit - 20 + 10 - 2 * 0.02) * 100 - 6 * 0.65
    assert fly.pnl(530.0, 1.0, RULE) == pytest.approx(expect)


def test_expiry_outside_dte_window_is_skipped() -> None:
    assert build_fly("2024-03-25", 509.8, _chain(), RULE) is None  # 3 days out


def test_settle_uses_last_close_on_or_before_expiry_and_waits_for_data() -> None:
    closes = pd.Series([1.0, 2.0, 3.0], index=["2024-03-27", "2024-03-28", "2024-04-01"])
    assert settle_price(closes, "2024-03-29") == 2.0  # Good Friday: last session before
    assert settle_price(closes, "2024-04-05") is None


def test_split_embargoes_in_sample_trades_that_expire_near_the_cut() -> None:
    entries = pd.date_range("2024-01-01", periods=20, freq="7D").strftime("%Y-%m-%d")
    expiries = (pd.to_datetime(entries) + pd.Timedelta(days=28)).strftime("%Y-%m-%d")
    book = pd.DataFrame({"entry": entries, "expiry": expiries})
    ins, hold = split(book, RULE)
    assert len(hold) == 6 and hold["entry"].iloc[0] == entries[14]
    assert ins["expiry"].max() < (
        pd.Timestamp(entries[14]) - pd.Timedelta(days=RULE["embargo_days"])
    ).strftime("%Y-%m-%d")


def test_put_side_loss_and_settle_between_strikes() -> None:
    fly = build_fly("2024-03-15", 509.8, _chain(), RULE)
    credit = 5.32 + 4.39 - 1.34 - 1.58
    # 490: short put -20, long put +10, two ITM legs.
    expect = (credit - 20 + 10 - 2 * 0.02) * 100 - 6 * 0.65
    assert fly.pnl(490.0, 1.0, RULE) == pytest.approx(expect)
    # 514: only the short call is in the money (by 4).
    assert fly.pnl(514.0, 1.0, RULE) == pytest.approx((credit - 4 - 0.02) * 100 - 5 * 0.65)


def test_weeks_skip_a_data_gap_but_keep_covered_zero_weeks() -> None:
    book = pd.DataFrame(
        {"entry": ["2024-01-01", "2024-06-03"], "expiry": ["2024-01-15", "2024-06-17"]}
    )
    weeks = _weeks(book)
    assert len(weeks) == 6  # 3 ISO weeks per trade, nothing from the gap between
    gated = book.assign(pnl_1x=[100.0, 0.0]).iloc[:1]
    assert weekly(gated, "pnl_1x", weeks).tolist() == [0.0, 0.0, 100.0, 0.0, 0.0, 0.0]


def test_gate_reads_the_prior_session_not_the_entry_day(tmp_path, monkeypatch) -> None:
    import flow_signals.studies.vrp as vrp

    days = ["2024-03-13", "2024-03-14", "2024-03-15"]
    panel = pd.DataFrame({"date": days, "gex_pct": [0.9, 0.1, 0.99], "vix_pct": [0.1, 0.9, 0.0]})
    monkeypatch.setattr(vrp, "gex_panel", lambda base: panel)
    monkeypatch.setattr(vrp, "entry_dates", lambda base: [("2024-03-15", 509.8)])
    pd.DataFrame(
        {"symbol": "SPY", "date": ["2024-03-15", "2024-03-28"], "close": [509.8, 511.0]}
    ).to_parquet(tmp_path / "us_equity_1d.parquet")
    chain = _chain().assign(date="2024-03-15")
    book = vrp.trades(tmp_path, chain, RULE)
    # Entry-day values (gex 0.99, vix 0.0) would switch both gates on; the prior day's
    # (gex 0.1, vix 0.9) switch both off.
    assert len(book) == 1
    assert not book["gate_gex"].iloc[0] and not book["gate_vix"].iloc[0]


def test_holdout_entries_never_appear_in_sample() -> None:
    entries = pd.date_range("2024-01-01", periods=30, freq="7D").strftime("%Y-%m-%d")
    expiries = (pd.to_datetime(entries) + pd.Timedelta(days=14)).strftime("%Y-%m-%d")
    ins, hold = split(pd.DataFrame({"entry": entries, "expiry": expiries}), RULE)
    assert set(ins["entry"]).isdisjoint(hold["entry"])
    assert ins["expiry"].max() < hold["entry"].min()
