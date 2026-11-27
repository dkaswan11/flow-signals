import numpy as np
import pandas as pd

from flow_signals.data.binance import (
    kline_frame,
    minute_bars_from_prints,
    prior_day_size_threshold,
)
from flow_signals.signals.order_flow import absorption_score, imbalance_score, threshold_long


def test_microsecond_and_millisecond_klines_share_a_clock() -> None:
    ms = pd.DataFrame(
        {
            "open_time": [1719792000000],
            "open": [1],
            "high": [2],
            "low": [1],
            "close": [2],
            "volume": [3],
            "taker_buy_base": [1],
        }
    )
    us = ms.copy()
    us["open_time"] = [1719792000000000]
    assert kline_frame(ms, "BTCUSDT", "1h")["ts"].iloc[0] == "2024-07-01T00:00:00Z"
    assert kline_frame(us, "BTCUSDT", "1m")["ts"].iloc[0] == "2024-07-01T00:00:00Z"


def test_buyer_maker_print_is_an_aggressor_sell() -> None:
    ts = pd.Series([1719792000000, 1719792001000])
    price = pd.Series([100.0, 101.0])
    qty = pd.Series([2.0, 3.0])
    # Second print is buyer-maker, so the seller was the aggressor.
    maker = pd.Series([False, True])
    bars = minute_bars_from_prints(ts, price, qty, maker)
    assert bars["volume"].iloc[0] == 5
    assert bars["taker_buy_volume"].iloc[0] == 2


def test_large_print_threshold_comes_from_the_previous_day() -> None:
    day1 = 1719792000000
    day2 = day1 + 86_400_000
    ts = pd.Series([day1, day1, day2, day2])
    qty = pd.Series([1.0, 1.0, 5.0, 100.0])
    prior = prior_day_size_threshold(ts, qty, 0.99)
    assert np.isnan(prior.iloc[0])
    assert np.isnan(prior.iloc[1])
    assert prior.iloc[2] == prior.iloc[3]
    assert prior.iloc[2] >= 1.0


def test_imbalance_ignores_the_future() -> None:
    buy = np.array([1.0, 0.0, 1.0, 0.0, 1.0])
    vol = np.array([1.0, 1.0, 1.0, 1.0, 1.0])
    before = imbalance_score(buy, vol, 3).copy()
    buy[-1] = 0.0
    after = imbalance_score(buy, vol, 3)
    assert np.isnan(before[1])
    assert before[2] == after[2]
    assert before[3] == after[3]
    assert before[-1] != after[-1]


def test_absorption_fades_a_down_bar_only_when_volume_is_extreme() -> None:
    opened = np.array([10.0] * 8)
    closed = np.array([10.01, 9.99, 10.02, 9.98, 10.01, 9.99, 10.0, 9.999])
    volume = np.array([1.0, 2.0, 1.5, 1.2, 1.8, 1.1, 1.4, 30.0])
    score = absorption_score(opened, closed, volume, vol_window=5, vol_z_min=1.5, ret_z_max=1.0)
    assert score[-1] == 1.0
    assert threshold_long(score, 0.0)[-1] == 1.0
    closed = closed.copy()
    closed[-1] = 10.001
    score_up = absorption_score(opened, closed, volume, vol_window=5, vol_z_min=1.5, ret_z_max=1.0)
    assert score_up[-1] == -1.0
    assert threshold_long(score_up, 0.0)[-1] == 0.0
