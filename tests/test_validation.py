import math

import numpy as np
import pandas as pd
import pytest

from flow_signals.costs import us_equity
from flow_signals.validation import (
    deflated_sharpe,
    dsr_for,
    expected_max_sharpe,
    norm_cdf,
    norm_ppf,
    pbo_cscv,
    placebo_gate_test,
    probabilistic_sharpe,
    random_entry_baseline,
    shuffle_gate_labels,
)
from intraday_synth import business_sessions, random_bars


@pytest.mark.parametrize("p", [1e-6, 0.01, 0.025, 0.3, 0.5, 0.9, 0.99, 0.999999])
def test_norm_ppf_inverts_the_cdf(p: float) -> None:
    assert norm_cdf(norm_ppf(p)) == pytest.approx(p, rel=1e-9, abs=1e-12)
    assert norm_ppf(0.975) == pytest.approx(1.959963985, abs=1e-8)


def test_dsr_is_one_half_at_the_expected_max_of_trial_sharpes() -> None:
    sr0 = expected_max_sharpe(12, 0.01)
    assert deflated_sharpe(sr0, 12, 0.01, 0.0, 3.0, 500) == pytest.approx(0.5)
    assert deflated_sharpe(sr0 + 0.05, 12, 0.01, 0.0, 3.0, 500) > 0.5
    assert expected_max_sharpe(1, 0.5) == 0.0


def test_dsr_matches_the_bailey_lopez_de_prado_example() -> None:
    # 2014 paper: annual SR 2.5 over 1250 days, 100 trials with annual SR variance 0.5,
    # skew -3, kurtosis 10 -> DSR about 0.90.
    sr = 2.5 / math.sqrt(250)
    dsr = deflated_sharpe(sr, 100, 0.5 / 250, -3.0, 10.0, 1250)
    assert dsr == pytest.approx(0.90, abs=0.005)
    assert probabilistic_sharpe(0.0, 0.0, 0.0, 3.0, 100) == pytest.approx(0.5)


def test_dsr_for_returns() -> None:
    rng = np.random.default_rng(1)
    r = rng.normal(0.001, 0.01, 1000)
    out = dsr_for(r, [0.1, 0.0, -0.05, 0.02])
    assert out["n_trials"] == 4 and out["n"] == 1000
    assert out["kurtosis"] == pytest.approx(3.0, abs=0.4) and 0.0 <= out["dsr"] <= 1.0


def test_pbo_of_pure_noise_is_near_one_half() -> None:
    rng = np.random.default_rng(7)
    vals = [pbo_cscv(rng.normal(0, 0.01, (480, 12)), n_splits=10)["pbo"] for _ in range(20)]
    assert np.mean(vals) == pytest.approx(0.5, abs=0.1)
    assert pbo_cscv(np.zeros((480, 12)), n_splits=10)["n_combinations"] == 252


def test_pbo_of_a_truly_better_config_is_near_zero() -> None:
    rng = np.random.default_rng(8)
    m = rng.normal(0, 0.01, (800, 10))
    m[:, 3] += 0.01
    assert pbo_cscv(m, n_splits=8)["pbo"] < 0.05
    with pytest.raises(ValueError):
        pbo_cscv(m, n_splits=5)


def test_placebo_shuffle_is_seedable_and_preserves_counts() -> None:
    labels = ["mr"] * 30 + ["tr"] * 20
    a, b = shuffle_gate_labels(labels, 3), shuffle_gate_labels(labels, 3)
    assert a.tolist() == b.tolist() and sorted(a.tolist()) == sorted(labels)
    assert a.tolist() != labels


def test_placebo_gate_detects_an_informative_gate() -> None:
    rng = np.random.default_rng(9)
    labels = np.where(rng.uniform(size=400) < 0.5, "mr", "tr")
    pnl = np.where(labels == "mr", 5.0, -5.0) + rng.normal(0, 3, 400)
    out = placebo_gate_test(pnl, labels, "mr", n_shuffles=200)
    assert out["beats_p95"] and out["p_value"] < 0.01
    noise = placebo_gate_test(rng.normal(0, 3, 400), labels, "mr", n_shuffles=200)
    assert noise["p_value"] > 0.01


def test_random_entry_baseline_keeps_time_of_day_and_charges_costs() -> None:
    sessions = business_sessions("2018-01-02", 20)
    flat = random_bars(sessions, seed=2)
    flat[["open", "high", "low", "close"]] = 100.0
    trade = {
        "entry_ts": pd.Timestamp(f"{sessions[0]} 10:00", tz="America/New_York"),
        "exit_ts": pd.Timestamp(f"{sessions[0]} 11:00", tz="America/New_York"),
        "shares": 10.0,
        "entry_px": 100.0,
    }
    cost = us_equity("SPY").at("1x")
    out = random_entry_baseline(flat, [trade], cost, actual_net=0.0, n_draws=50)
    rate = cost.half_spread_rate + cost.slippage_rate
    assert out["mean_net"] == pytest.approx(-1000.0 * rate * 2)
    assert out["p_value"] == pytest.approx(1 / 51)
    assert random_entry_baseline(flat, [], cost)["n_draws"] == 0
