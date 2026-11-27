import math

import pytest

from flow_signals.preregister import CONFLUENCE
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
