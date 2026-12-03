import pytest

from metrics.services.stats_utils import rate, wilson_ci


def test_wilson_matches_reference_values():
    # Reference: Wilson score interval, e.g. R binom::binom.wilson
    assert wilson_ci(5, 10) == (23.7, 76.3)
    assert wilson_ci(81, 263) == pytest.approx((25.5, 36.6), abs=0.1)


def test_wilson_stays_in_bounds_at_the_extremes():
    low, high = wilson_ci(0, 10)
    assert low == 0.0 and 25 < high < 35       # not the Wald [0, 0]
    low, high = wilson_ci(10, 10)
    assert high == 100.0 and 65 < low < 75     # not the Wald [100, 100]


def test_wilson_narrows_with_sample_size():
    small = wilson_ci(3, 6)
    large = wilson_ci(300, 600)
    assert (small[1] - small[0]) > 5 * (large[1] - large[0])


def test_wilson_empty_denominator():
    assert wilson_ci(0, 0) == (None, None)


def test_rate_shape_and_thin_flag(settings):
    r = rate(3, 6)
    assert r == {"count": 3, "n": 6, "pct": 50.0, "ci_low": 18.8, "ci_high": 81.2, "low_n": True}
    assert rate(30, 60)["low_n"] is False
    settings.RATE_MIN_N = 5
    assert rate(3, 6)["low_n"] is False


def test_rate_with_no_denominator_is_not_flagged():
    r = rate(0, 0)
    assert r["pct"] == 0 and r["ci_low"] is None and r["ci_high"] is None
    assert r["low_n"] is False
