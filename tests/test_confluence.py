import math
from pathlib import Path

import pytest

from flow_signals.contracts import REPORT_KEYS
from flow_signals.preregister import CONFLUENCE, trial_count
from flow_signals.signals.confluence import (
    gate,
    mr_stop,
    nearest_support,
    playbook_active,
    score_mr,
    score_tr,
    size_multiplier,
    tr_stop,
    tr_target,
)
from flow_signals.studies.confluence import run
from intraday_synth import business_sessions, context, random_bars

NAN = math.nan


def _mr_row(**kw) -> dict:
    row = {
        "close": 100.0,
        "atr5": 0.4,
        "vwap": 101.0,
        "vwap_z": -1.2,
        "pdl": 99.95,
        "prior_val": 98.0,
        "prior_poc": 102.0,
        "orb_low": 99.0,
        "rvol": 1.0,
        "cvd15_z": 0.3,
        "structure": "range",
        "vixy_ret": -0.001,
    }
    return {**row, **kw}


def _tr_row(**kw) -> dict:
    row = {
        "close": 101.0,
        "atr5": 0.4,
        "orb_high": 100.5,
        "orb_mid": 100.0,
        "vwap": 100.6,
        "vwap_z": 0.8,
        "vwap_slope": 1.0,
        "rvol": 2.0,
        "cvd30_z": 1.5,
        "structure": "up",
        "pdh": 100.8,
        "prior_poc": 99.0,
    }
    return {**row, **kw}


def test_score_mr_counts_each_confluence() -> None:
    score, items = score_mr(_mr_row())
    assert score == 6 and all(items.values())
    score, items = score_mr(_mr_row(vwap_z=-0.5, rvol=1.5, structure="down", vixy_ret=NAN))
    assert score == 2
    assert not items["vwap_stretch"] and not items["low_rvol"] and not items["vixy_easing"]


def test_mr_support_distance_uses_threshold_from_preregister() -> None:
    band = CONFLUENCE["mr_level_atr"] * 0.4
    assert score_mr(_mr_row(pdl=100.0 - band))[1]["near_support"]
    assert not score_mr(_mr_row(pdl=100.0 - band - 0.01, orb_low=NAN))[1]["near_support"]
    assert nearest_support(_mr_row()) == ("pdl", 99.95)


def test_score_tr_requires_the_orb_break() -> None:
    score, items = score_tr(_tr_row())
    assert score == 6 and all(items.values())
    score, items = score_tr(_tr_row(close=100.4, pdh=90.0))
    assert score == 0 and not items["orb_break"] and items["above_pdh_or_poc"]
    score, _ = score_tr(_tr_row(vwap_slope=-1.0, rvol=1.0))
    assert score == 4


def test_stops_and_targets() -> None:
    # Within 0.25 ATR of the level the 0.5 ATR floor always binds.
    assert mr_stop(100.0, _mr_row()) == pytest.approx(100.0 - 0.2)
    # Far level: distance + 0.1 ATR.
    assert mr_stop(100.0, _mr_row(pdl=99.0, orb_low=NAN)) == pytest.approx(100.0 - 1.04)
    # TR: nearer of ORB mid (1.0 below) and VWAP (0.4 below) -> 0.4, above the 0.2 floor.
    stop = tr_stop(101.0, _tr_row())
    assert stop == pytest.approx(100.6)
    assert tr_stop(101.0, _tr_row(vwap=100.95)) == pytest.approx(100.8)
    assert tr_target(101.0, stop) == pytest.approx(101.0 + 2 * 0.4)


def test_gates() -> None:
    assert gate("gex", {"gex": 1e9}) == "mr" and gate("gex", {"gex": -1.0}) == "tr"
    assert gate("gex", {"gex": NAN}) == "none"
    assert gate("nogate", {}) == "both"
    level = CONFLUENCE["vix_gate_level"]
    assert gate("vix", {"vix_prior_close": level - 0.01}) == "mr"
    assert gate("vix", {"vix_prior_close": level}) == "tr"
    assert playbook_active("both", "tr") and not playbook_active("mr", "tr")
    with pytest.raises(ValueError):
        gate("dix", {})


@pytest.mark.parametrize(
    ("ctx", "expected"),
    [
        ({"gex_pct": 0.1, "vix_prior_close": 15.0}, 0.5),
        ({"gex_pct": 0.2, "vix_prior_close": 15.0}, 0.75),
        ({"gex_pct": 0.5, "vix_prior_close": 15.0}, 0.75),
        ({"gex_pct": 0.9, "vix_prior_close": 15.0}, 1.0),
        ({"gex_pct": 0.9, "vix_prior_close": 31.0}, 0.5),
        ({"gex_pct": 0.9, "vix_prior_close": 31.0, "is_opex": True}, 0.25),
        ({"gex_pct": 0.3, "vix_prior_close": 12.0, "is_opex": True}, 0.375),
        ({"gex_pct": NAN, "vix_prior_close": 12.0, "is_opex": NAN}, 0.5),
    ],
)
def test_size_multiplier(ctx: dict, expected: float) -> None:
    assert size_multiplier(ctx) == pytest.approx(expected)


def test_study_returns_nothing_without_minute_data(tmp_path: Path) -> None:
    assert run(tmp_path) == []


def test_study_reports_every_config_baselines_and_the_holdout(tmp_path: Path) -> None:
    sessions = business_sessions("2017-11-01", 80) + business_sessions("2025-12-01", 6)
    bars = random_bars(sessions, seed=21)
    bars.to_parquet(tmp_path / "spy_1m.parquet")
    vixy = bars.assign(open=bars["open"] * 0.2, close=bars["close"] * 0.2)
    vixy.to_parquet(tmp_path / "vixy_1m.parquet")
    context(sessions, seed=4).to_parquet(tmp_path / "intraday_context.parquet")
    reports = run(tmp_path)
    assert all(set(REPORT_KEYS) <= set(r) for r in reports)
    by = {
        (r["strategy"], r["assumptions"]["split"], r["assumptions"]["slippage_multiplier"]): r
        for r in reports
    }
    configs = [
        f"conf_{pb}_k{k}_{g}"
        for pb in ("mr", "tr")
        for k in (4, 5)
        for g in ("gex", "nogate", "vix")
    ]
    for slip in ("1x", "2x"):
        for name in configs:
            rep = by[(name, "wf_oos", slip)]
            assert rep["assumptions"]["n_strategies_tried"] == trial_count()
            assert "pbo" in rep["assumptions"]["pbo"] and "dsr" in rep["assumptions"]["dsr"]
        for base in ("baseline_buy_hold", "baseline_orb_only", "baseline_vwap_fade"):
            assert (base, "wf_oos", slip) in by
        assert ("conf_mr_wf_gex", "wf_oos_selected", slip) in by
        assert by[("conf_tr_wf_vix", "holdout", slip)]["data_window"]["start"] == "2025-12-01"
    assert "placebo_gate" in by[("conf_mr_k4_gex", "wf_oos", "1x")]["assumptions"]
    wf = by[("conf_mr_wf_nogate", "wf_oos_selected", "1x")]["assumptions"]
    assert wf["walk_forward_blocks"][0]["test_start"] == "2018-01-02"
    assert wf["walk_forward_blocks"][0]["k"] in CONFLUENCE["k_grid"]
    assert len({r["run_id"] for r in reports}) == len(reports)
