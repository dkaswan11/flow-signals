import numpy as np

from flow_signals.studies.meta_filter import (
    FEATURES,
    GBM,
    Logit,
    features_of,
    filtered_playbook,
)


def test_logit_learns_a_real_signal_and_stays_calibrated_on_noise() -> None:
    rng = np.random.default_rng(0)
    x = rng.normal(size=(2000, 3))
    y = (x[:, 0] + 0.3 * rng.normal(size=2000) > 0).astype(float)
    p = Logit(0.1).fit(x, y).predict(x)
    assert ((p > 0.5) == (y > 0)).mean() > 0.85
    noise = Logit(0.1).fit(x, rng.integers(0, 2, 2000).astype(float)).predict(x)
    assert abs(noise.mean() - 0.5) < 0.05 and noise.std() < 0.05  # no fake confidence


def test_gbm_handles_a_one_class_window() -> None:
    x = np.zeros((10, 2))
    assert (GBM().fit(x, np.zeros(10)).predict(x) == 0).all()


def test_features_are_point_in_time_and_nan_safe() -> None:
    row = {
        "tr_items": {"orb_break": True},
        "tr_score": 5,
        "close": 500.0,
        "atr5": 1.0,
        "vwap_z": float("nan"),
        "_close_mod": 60,
    }
    x = features_of(row, {"gex_pct": 0.8})
    assert len(x) == len(FEATURES) and np.isfinite(x).all()
    assert x[0] == 1.0 and x[FEATURES.index("atr_frac")] == 0.002
    assert x[FEATURES.index("vix_pct")] == 0.5  # missing context -> neutral 0.5, never a future value


def test_filtered_playbook_skips_low_probability_candidates() -> None:
    class Fixed:
        def __init__(self, p: float) -> None:
            self.p = p

        def predict(self, x):
            return np.full(len(x), self.p)

    row = {"tr_score": 5, "tr_items": {"orb_break": True}, "session": "2024-01-02", "close": 1.0}
    assert filtered_playbook(4, {}, Fixed(0.6), 0.5).entry(row, None)[0]
    assert not filtered_playbook(4, {}, Fixed(0.4), 0.5).entry(row, None)[0]
    assert not filtered_playbook(4, {}, Fixed(0.9), 0.5).entry({**row, "tr_score": 2}, None)[0]
