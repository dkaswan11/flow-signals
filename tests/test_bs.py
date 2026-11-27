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
