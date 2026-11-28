import math

from flow_signals.bs import call_delta, dealer_dollar_gamma, gamma


def test_atm_gamma_matches_the_closed_form() -> None:
    spot = strike = 100.0
    sigma = 0.2
    t_years = 1.0
    got = gamma(spot, strike, t_years, sigma, rate=0.0, div=0.0)
    d1 = 0.5 * sigma * sigma / sigma
    expected = math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi) / (spot * sigma)
    assert abs(got - expected) < 1e-12


def test_put_gamma_flips_the_dealer_sign() -> None:
    call = dealer_dollar_gamma(0.02, 10, 100, right="C")
    put = dealer_dollar_gamma(0.02, 10, 100, right="P")
    assert call == 2000
    assert put == -2000
    assert call_delta(100, 100, 1.0, 0.2, 0.0, 0.0) > 0.5


def test_gamma_carries_the_dividend_discount() -> None:
    # Gamma = e^(-qT) phi(d1) / (S sigma sqrt T). Pinned so the factor cannot drop out again.
    spot, strike, t, sigma, r, q = 700.0, 690.0, 30 / 365.25, 0.15, 0.04, 0.012
    vol_sqrt = sigma * math.sqrt(t)
    d1 = (math.log(spot / strike) + (r - q + 0.5 * sigma * sigma) * t) / vol_sqrt
    pdf = math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi)
    expected = math.exp(-q * t) * pdf / (spot * vol_sqrt)
    assert abs(gamma(spot, strike, t, sigma, r, q) - expected) < 1e-15
