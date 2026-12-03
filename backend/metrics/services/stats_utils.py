import math

from metrics.services.km_utils import _Z95

_DEFAULT_MIN_N = 10


def rate_min_n():
    """
    Denominator below which a rate is flagged as too thin to support
    conclusions. Configurable via settings.RATE_MIN_N.
    """
    from django.conf import settings

    return getattr(settings, "RATE_MIN_N", _DEFAULT_MIN_N)


def wilson_ci(successes, n):
    """
    Wilson score 95% CI for a binomial proportion, as percentages (1 dp).
    Preferred over the Wald interval because it stays inside [0, 100] and keeps
    sensible width at small n and at 0% / 100%.
    Returns (low, high), or (None, None) when n == 0.
    """
    if not n:
        return None, None
    p = successes / n
    z2 = _Z95 ** 2
    denom = 1 + z2 / n
    centre = (p + z2 / (2 * n)) / denom
    half = _Z95 * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denom
    return (
        round(max(0.0, centre - half) * 100, 1),
        round(min(1.0, centre + half) * 100, 1),
    )


def rate(successes, n):
    """
    A proportion with its uncertainty: {count, n, pct, ci_low, ci_high, low_n}.
    """
    ci_low, ci_high = wilson_ci(successes, n)
    return {
        "count":   successes,
        "n":       n,
        "pct":     round(successes / n * 100, 1) if n else 0,
        "ci_low":  ci_low,
        "ci_high": ci_high,
        "low_n":   0 < n < rate_min_n(),
    }
