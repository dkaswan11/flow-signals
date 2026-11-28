import numpy as np
import pandas as pd
import pytest

from flow_signals.costs import us_equity
from flow_signals.features.intraday import build_features
from flow_signals.intraday_backtest import prepare, run_backtest
from flow_signals.intraday_playbooks import Playbook, confluence_playbook
from flow_signals.metrics import block_bootstrap_ci
from flow_signals.preregister import CONFLUENCE, STARTING_EQUITY
from intraday_synth import TZ, bars_from_path, business_sessions, context, random_bars

COST = us_equity("SPY").at("1x")


def _ts(session: str, hhmm: str) -> pd.Timestamp:
    return pd.Timestamp(f"{session} {hhmm}", tz=TZ)


def _flat_session(session: str, *, half_day: bool = False, px: float = 100.0) -> pd.DataFrame:
    n = 210 if half_day else 390
    return bars_from_path(session, np.full(n, px), np.full(n, px), half_day=half_day)


def _fixed_features(bars: pd.DataFrame, atr5: float = 0.4) -> pd.DataFrame:
    feats = build_features(bars)
    feats["atr5"] = atr5
    for col in ("vwap", "orb_mid", "orb_low", "pdl", "prior_val", "prior_poc"):
        feats[col] = np.nan
    return feats


def _at_times(times: set[str], exits: str = "tr", window=("09:30", "16:00")) -> Playbook:
    def entry(row, _prev):
        hit = row["close_ts"].strftime("%H:%M") in times
        return hit, int(hit), {}

    return Playbook("test", "mr", window, entry, exits)


def _run(bars, feats, pb, ctx=None, **kw):
    return run_backtest(prepare(bars, feats, ctx), pb, COST, **kw)


def _set_minute(bars: pd.DataFrame, ts: pd.Timestamp, **values) -> pd.DataFrame:
    out = bars.copy()
    for col, val in values.items():
        out.loc[out["ts"] == ts, col] = val
    return out


def test_entry_fills_at_next_open_and_stop_beats_target_in_the_same_minute() -> None:
    day = "2018-01-02"
    bars = _flat_session(day)
    bars = _set_minute(bars, _ts(day, "10:05"), open=100.02)
    bars = _set_minute(bars, _ts(day, "10:07"), low=99.7, high=100.5)
    res = _run(bars, _fixed_features(bars), _at_times({"10:05"}))
    trade = res.trades[0]
    assert trade["entry_ts"] == _ts(day, "10:05") and trade["entry_px"] == 100.02
    # Distance 0.5 ATR5 = 0.2 from the decision close; 2R target = 100.42.
    assert trade["stop"] == pytest.approx(99.82) and trade["target"] == pytest.approx(100.42)
    extra = CONFLUENCE["stop_extra_bp"] / 1e4
    assert trade["reason"] == "stop" and trade["exit_ts"] == _ts(day, "10:07")
    assert trade["exit_px"] == pytest.approx(99.82 * (1 - extra))


def test_target_fills_when_only_the_target_is_touched() -> None:
    day = "2018-01-02"
    bars = _set_minute(_flat_session(day), _ts(day, "10:20"), high=100.5)
    trade = _run(bars, _fixed_features(bars), _at_times({"10:05"})).trades[0]
    assert trade["reason"] == "target" and trade["exit_px"] == pytest.approx(100.4)


def test_flat_by_1555_and_1255_on_half_days() -> None:
    full, half = "2018-01-02", "2018-01-03"
    bars = pd.concat([_flat_session(full), _flat_session(half, half_day=True)], ignore_index=True)
    res = _run(bars, _fixed_features(bars), _at_times({"11:00"}, exits="hold"))
    by_day = {t["session"]: t for t in res.trades}
    assert by_day[full]["exit_ts"] == _ts(full, "15:55") and by_day[full]["reason"] == "flat_by"
    assert by_day[half]["exit_ts"] == _ts(half, "12:55") and by_day[half]["reason"] == "flat_by"


def test_half_day_flag_from_context_and_no_entry_after_flat_by() -> None:
    day = "2018-01-02"
    bars = _flat_session(day)
    ctx = context([day], half_day=True)
    res = _run(bars, _fixed_features(bars), _at_times({"11:00", "13:30"}, "hold"), ctx)
    assert [t["exit_ts"] for t in res.trades] == [_ts(day, "12:55")]


def test_mr_time_stop_after_90_minutes() -> None:
    day = "2018-01-02"
    bars = _flat_session(day)
    feats = _fixed_features(bars)
    feats["vwap"] = 101.0  # target never reached
    trade = _run(bars, feats, _at_times({"10:30"}, exits="mr")).trades[0]
    assert trade["reason"] == "time_stop" and trade["exit_ts"] == _ts(day, "12:00")


def test_tr_trails_on_a_close_below_vwap() -> None:
    day = "2018-01-02"
    bars = _flat_session(day)
    feats = _fixed_features(bars)
    feats["vwap"] = 99.0
    feats.loc[feats["close_ts"] == _ts(day, "11:00"), "vwap"] = 100.1
    trade = _run(bars, feats, _at_times({"10:30"})).trades[0]
    assert trade["reason"] == "vwap_trail" and trade["exit_ts"] == _ts(day, "11:00")
    assert trade["exit_decision_ts"] == _ts(day, "11:00")


def test_daily_loss_stop_ends_the_day() -> None:
    days = ["2018-01-02", "2018-01-03"]
    frames = []
    for day in days:
        b = _flat_session(day)
        b = _set_minute(b, _ts(day, "10:10"), low=99.0)
        frames.append(b)
    bars = pd.concat(frames, ignore_index=True)
    feats = _fixed_features(bars)
    pb = _at_times({"10:05", "11:00"})
    loose = _run(bars, feats, pb)
    assert len(loose.trades) == 4 and loose.sim.halted_days == 0
    # No context -> size x0.5: 62.5 shares lose ~$15.6 on the stop, past a $10 daily line.
    tight = {**CONFLUENCE, "daily_loss_frac": 0.001}
    res = _run(bars, feats, pb, params=tight)
    assert [t["session"] for t in res.trades] == days
    assert res.sim.halted_days == 2 and all(t["reason"] == "stop" for t in res.trades)


def test_weekly_loss_pause_resumes_next_week() -> None:
    days = business_sessions("2018-01-01", 8)  # Mon 1st .. Wed 10th
    frames = [_set_minute(_flat_session(d), _ts(d, "10:10"), low=99.0) for d in days]
    bars = pd.concat(frames, ignore_index=True)
    params = {**CONFLUENCE, "weekly_loss_frac": 0.003}
    res = _run(bars, _fixed_features(bars), _at_times({"10:05"}), params=params)
    traded = [t["session"] for t in res.trades]
    assert traded == [days[0], days[1], days[5], days[6]]


def test_sizing_caps_and_risk_fraction() -> None:
    day = "2018-01-02"
    bars = _set_minute(_flat_session(day), _ts(day, "10:10"), low=99.0)
    ctx = context([day], gex_pct=0.9, vix_prior_close=15.0)
    trade = _run(bars, _fixed_features(bars, 1.0), _at_times({"10:05"}), ctx).trades[0]
    risk = CONFLUENCE["risk_per_trade_frac"] * STARTING_EQUITY
    assert trade["shares"] == pytest.approx(risk / 0.5)
    wide = _run(bars, _fixed_features(bars, atr5=0.001), _at_times({"10:05"}), ctx).trades[0]
    assert wide["shares"] == pytest.approx(STARTING_EQUITY / 100.0)


def test_kill_switch_max_entries_and_costs() -> None:
    sessions = business_sessions("2018-01-02", 3)
    bars = pd.concat([_flat_session(d) for d in sessions], ignore_index=True)
    feats = _fixed_features(bars)
    always = Playbook("always", "mr", ("10:00", "15:00"), lambda r, p: (True, 1, {}), "mr")
    feats["vwap"] = 100.0  # MR target equals price: fills at once
    res = _run(bars, feats, always)
    per_day = pd.Series([t["session"] for t in res.trades]).value_counts()
    assert (per_day == CONFLUENCE["max_entries_per_day"]).all()
    assert res.sim.net_pnl == pytest.approx(res.sim.gross_pnl - res.sim.slippage_cost * 2)
    assert res.sim.net_pnl < 0 and res.daily["session"].tolist() == sessions
    assert _run(bars, feats, always, kill_switch=True).trades == []


def test_gate_switches_playbooks_off() -> None:
    sessions = business_sessions("2018-01-02", 2)
    bars = pd.concat([_flat_session(d) for d in sessions], ignore_index=True)
    ctx = context(sessions, gex=[1e9, -1e9])
    res = _run(bars, _fixed_features(bars), _at_times({"10:05"}), ctx, gate_name="gex")
    assert [t["session"] for t in res.trades] == [sessions[0]]
    labels = {sessions[0]: "tr", sessions[1]: "both"}
    res = _run(bars, _fixed_features(bars), _at_times({"10:05"}), ctx, gate_labels=labels)
    assert [t["session"] for t in res.trades] == [sessions[1]]


def _random_setup(seed: int = 11, n: int = 45):
    sessions = business_sessions("2018-01-02", n)
    bars = random_bars(sessions, seed=seed)
    vixy = bars.assign(close=bars["close"] * 0.3, open=bars["open"] * 0.3)
    return sessions, bars, vixy


def _comparable(trades: list[dict], before: pd.Timestamp) -> list[dict]:
    return [t for t in trades if t["exit_ts"] < before and t["reason"] != "session_end"]


@pytest.mark.parametrize("kind", ["mr", "tr"])
def test_appending_future_bars_does_not_change_earlier_decisions(kind: str) -> None:
    sessions, bars, vixy = _random_setup()
    cut = _ts(sessions[38], "12:00")
    pb = confluence_playbook(kind, 3)
    full = _run(bars, build_features(bars, vixy), pb)
    past_bars, past_vixy = bars[bars["ts"] < cut], vixy[vixy["ts"] < cut]
    part = _run(past_bars, build_features(past_bars, past_vixy), pb)
    before = cut - pd.Timedelta(minutes=5)
    assert _comparable(full.trades, before) == _comparable(part.trades, before)
    assert len(_comparable(full.trades, before)) > 0


def test_shifting_features_later_does_not_change_decisions_before_the_shift() -> None:
    sessions, bars, vixy = _random_setup(seed=12)
    feats = build_features(bars, vixy)
    pivot = _ts(sessions[35], "11:00")
    later = feats["close_ts"] >= pivot
    cols = [c for c in feats.columns if c not in ("session", "slot", "ts", "close_ts")]
    shifted = feats.copy()
    shifted.loc[later, cols] = feats[cols].shift(1)[later].to_numpy()
    pb = confluence_playbook("mr", 3)
    base, moved = _run(bars, feats, pb), _run(bars, shifted, pb)
    assert _comparable(base.trades, pivot) == _comparable(moved.trades, pivot)
    assert len(_comparable(base.trades, pivot)) > 0


def test_daily_pnl_feeds_the_bootstrap() -> None:
    sessions, bars, vixy = _random_setup(seed=13, n=30)
    res = _run(bars, build_features(bars, vixy), confluence_playbook("mr", 3))
    assert len(res.daily) == len(sessions) == res.sim.n_days
    assert res.daily["net_pnl"].sum() == pytest.approx(res.sim.net_pnl)
    ci = block_bootstrap_ci(res.daily["net_pnl"].to_numpy(), STARTING_EQUITY, 252.0, n_boot=50)
    assert ci is None or ci["ci_low"] <= ci["ci_high"]
    assert res.notes["has_vixy"]
