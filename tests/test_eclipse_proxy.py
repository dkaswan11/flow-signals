import numpy as np
import pandas as pd
import pytest

from flow_signals.features.heikin import ha_green, heikin_ashi
from flow_signals.studies.eclipse_proxy import diagnostic, ha_playbook


def test_heikin_ashi_matches_hand_calculation() -> None:
    o, h, lo, c = [10.0, 11.0], [12.0, 13.0], [9.0, 10.0], [11.0, 12.0]
    ha_open, ha_close = heikin_ashi(np.array(o), np.array(h), np.array(lo), np.array(c))
    assert ha_close.tolist() == pytest.approx([10.5, 11.5])
    assert ha_open.tolist() == pytest.approx([10.5, (10.5 + 10.5) / 2])
    assert ha_green(np.array(o), np.array(h), np.array(lo), np.array(c)).tolist() == [False, True]


def test_heikin_ashi_never_looks_ahead() -> None:
    rng = np.random.default_rng(0)
    c = 100 + np.cumsum(rng.normal(0, 1, 50))
    o = np.concatenate(([100.0], c[:-1]))
    h, lo = np.maximum(o, c) + 0.5, np.minimum(o, c) - 0.5
    full = ha_green(o, h, lo, c)
    cut = ha_green(o[:30], h[:30], lo[:30], c[:30])
    assert (full[:30] == cut).all()  # adding future bars never changes past colours


def test_ha_playbook_requires_both_the_tr_score_and_a_green_bar() -> None:
    pb = ha_playbook(4)
    row = {"tr_score": 5, "tr_items": {"orb_break": True}, "ha_green": True}
    assert pb.entry(row, None)[0]
    assert not pb.entry({**row, "ha_green": False}, None)[0]
    assert not pb.entry({**row, "tr_score": 3}, None)[0]
    assert pb.side == "tr" and pb.exits == "tr"


def test_diagnostic_agreement_can_be_high_while_next_bar_is_a_coin_flip() -> None:
    rng = np.random.default_rng(1)
    n = 4000
    c = 100 * np.cumprod(1 + rng.normal(0, 0.01, n))  # random walk: no next-bar edge exists
    o = np.concatenate(([100.0], c[:-1]))
    frame = pd.DataFrame({"open": o, "high": np.maximum(o, c), "low": np.minimum(o, c), "close": c})
    d = diagnostic(frame)
    assert d["agree_with_trend"] > 0.6  # smoothed colour "matches the trend" often
    assert abs(d["next_bar_hit"] - 0.5) < 0.03  # but calls the next bar at chance
