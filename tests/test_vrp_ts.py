import numpy as np
import pandas as pd

from flow_signals.studies.vrp_ts import add_ts_gate, prior_ratio, ts_ratio, verdict


def test_ratio_uses_only_dates_both_indexes_printed() -> None:
    vix = pd.DataFrame({"date": ["2024-01-02", "2024-01-03", "2024-01-04"], "close": [12, 15, 30]})
    v3m = pd.DataFrame({"date": ["2024-01-02", "2024-01-04"], "vix3m": [15.0, 25.0]})
    r = ts_ratio(vix, v3m)
    assert r.to_dict() == {"2024-01-02": 0.8, "2024-01-04": 1.2}


def test_gate_reads_the_prior_session_never_the_entry_day() -> None:
    r = pd.Series({"2024-01-02": 0.8, "2024-01-03": 1.3})
    assert prior_ratio(r, "2024-01-03") == 0.8  # same-day 1.3 is not visible yet
    assert prior_ratio(r, "2024-01-04") == 1.3
    assert np.isnan(prior_ratio(r, "2024-01-20"))  # stale beyond 5 days -> gate off
    assert np.isnan(prior_ratio(r, "2024-01-02"))
    book = pd.DataFrame({"entry": ["2024-01-03", "2024-01-04", "2024-01-20"]})
    assert add_ts_gate(book, r, 1.0)["gate_ts"].tolist() == [True, False, False]


def _hold(sharpe: float, lo: float, trades: int, edge: float) -> dict:
    return {
        "ts.1x": {"sharpe": sharpe, "ci": [lo, 2.0], "trades": trades},
        "ts_minus_all": {"point": edge},
    }


def test_verdict_needs_every_condition() -> None:
    assert verdict(_hold(1.2, 0.1, 45, 0.4), 0.97, [0.2, 0.3])["verdict"] == "GO (candidate)"
    assert verdict(_hold(1.2, 0.1, 45, 0.4), 0.80, [0.2, 0.3])["verdict"] == "NO-GO"
    assert verdict(_hold(1.2, 0.1, 45, 0.2), 0.97, [0.2, 0.3])["verdict"] == "NO-GO"
    assert verdict(_hold(1.2, 0.1, 30, 0.4), 0.97, [0.2, 0.3])["verdict"] == "NO-GO"
    assert verdict(_hold(1.2, 0.1, 45, 0.4), 0.97, [0.2, -0.1])["verdict"] == "NO-GO"
