import numpy as np

from flow_signals.features import past_zscore, rolling_past_mean_std, rolling_sum_inclusive


def test_rolling_windows_match_a_hand_count() -> None:
    values = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    summed = rolling_sum_inclusive(values, 2)
    assert np.isnan(summed[0])
    assert summed[1:].tolist() == [3.0, 5.0, 7.0, 9.0]
    mean, std = rolling_past_mean_std(values, 3)
    assert mean[3] == 2.0
    assert mean[4] == 3.0
    assert std[3] == 1.0
    assert std[4] == 1.0
    z = past_zscore(values, 3)
    assert z[3] == 2.0
    assert z[4] == 2.0


def test_future_observation_does_not_change_the_past_score() -> None:
    values = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    before = past_zscore(values, 3).copy()
    values[-1] = 100.0
    after = past_zscore(values, 3)
    assert before[3] == after[3]
    assert after[4] != before[4]
