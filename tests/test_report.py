import numpy as np

from flow_signals.contracts import REPORT_KEYS, require_report
from flow_signals.metrics import hit_rate, information_coefficient, sharpe_ratio
from flow_signals.studies.fixture import run


def test_rank_correlation_and_hit_rate() -> None:
    score = np.array([1.0, 2.0, 3.0, 4.0])
    assert information_coefficient(score, score) == 1
    assert information_coefficient(score, -score) == -1
    assert hit_rate(np.array([1.0, -1.0]), np.array([0.2, -0.3])) == 1
    assert sharpe_ratio(np.array([0.01, 0.01]), 252) is None


def test_fixture_report_has_the_shared_keys() -> None:
    report = run()[0]
    require_report(report)
    for key in REPORT_KEYS:
        assert key in report
    assert report["assumptions"]["research"] is False
    assert report["net_pnl"] == round(
        report["gross_pnl"]
        - report["fees"]
        - report["slippage_cost"]
        - report["assumptions"]["spread_cost"],
        6,
    )
    assert report["assumptions"]["no_lookahead"] is True
