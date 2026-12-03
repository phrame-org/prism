import bisect
import math
from collections import Counter, defaultdict

import numpy as np
from scipy import stats

_Z95 = 1.96
_DEFAULT_MIN_EVENTS = 10


def min_events():
    """
    Events threshold below which a KM estimate or comparison is flagged as too
    thin to support conclusions. Configurable via settings.KM_MIN_EVENTS.
    """
    from django.conf import settings

    return getattr(settings, "KM_MIN_EVENTS", _DEFAULT_MIN_EVENTS)


def _loglog_ci(survival, greenwood):
    """
    95% CI for S(t) from Greenwood's variance on the complementary log-log
    scale (Kalbfleisch & Prentice). Unlike the plain Wald interval it always
    stays inside [0, 1] and behaves sensibly for small cohorts.
    Only defined for 0 < S < 1.
    """
    se = math.sqrt(greenwood) / abs(math.log(survival))
    theta = math.exp(_Z95 * se)
    return survival ** theta, survival ** (1 / theta)


def km_curve(times_events):
    """
    Kaplan-Meier estimator.
    times_events: list of (duration_months, event) where event=True means the endpoint occurred.
    Returns list of {time, survival, at_risk, ci_lower, ci_upper} step points.

    CI is the 95% log-log (complementary log-log) interval on Greenwood's
    variance. Before the first event S = 1 and the interval is degenerate
    [1, 1]. If the curve reaches 0 the variance is undefined: the lower bound
    is 0 and the upper bound is carried forward from the previous step, so the
    band never collapses to false certainty.
    """
    if not times_events:
        return []

    buckets = defaultdict(lambda: {"d": 0, "c": 0})
    for t, event in times_events:
        t_key = round(t, 1)  # bucket at display precision so same-month events merge
        if event:
            buckets[t_key]["d"] += 1
        else:
            buckets[t_key]["c"] += 1

    n         = len(times_events)
    at_risk   = n
    survival  = 1.0
    greenwood = 0.0  # running Greenwood variance sum: sum d/(n*(n-d))
    result    = [{"time": 0.0, "survival": 1.0, "at_risk": n,
                  "ci_lower": 1.0, "ci_upper": 1.0}]
    last_time = max(buckets)

    for t in sorted(buckets):
        d = buckets[t]["d"]
        c = buckets[t]["c"]
        if d > 0 and at_risk > 0:
            survival *= 1 - d / at_risk
            if at_risk != d:
                greenwood += d / (at_risk * (at_risk - d))
                ci_lower, ci_upper = _loglog_ci(survival, greenwood)
            else:
                # Everyone still at risk had the event: S = 0, variance undefined.
                ci_lower, ci_upper = 0.0, result[-1]["ci_upper"]
            result.append({
                "time":     t,
                "survival": round(survival, 4),
                "at_risk":  at_risk,  # at_risk before events, per KM convention
                "ci_lower": round(max(0.0, ci_lower), 4),
                "ci_upper": round(min(1.0, ci_upper), 4),
            })
        # Retain the observed follow-up horizon even when the final observation
        # is censored. With no events, the curve is a flat line through follow-up,
        # not a lone origin point that chart clients mistake for missing data.
        if t == last_time and t > result[-1]["time"]:
            result.append({**result[-1], "time": t, "at_risk": at_risk})
        at_risk -= d + c

    return result


def km_median(curve):
    for pt in curve:
        if pt["survival"] <= 0.5:
            return pt["time"]
    return None


def km_median_ci(curve):
    """
    95% CI for the median (Brookmeyer-Crowley): the times at which the lower
    and upper confidence bands of S(t) first reach 0.5. Either limit is None
    when its band never reaches 0.5 within follow-up (not estimable).
    """
    lower = next((pt["time"] for pt in curve if pt["ci_lower"] <= 0.5), None)
    upper = next((pt["time"] for pt in curve if pt["ci_upper"] <= 0.5), None)
    return lower, upper


def at_risk_monthly(times_events):
    """
    Number still at risk at each whole month m = 0..floor(max follow-up):
    subjects whose (display-rounded) time is >= m. Index = month. Feeds the
    number-at-risk table; past the end of the list nobody is at risk.
    """
    if not times_events:
        return []
    times = sorted(round(t, 1) for t, _ in times_events)
    n = len(times)
    return [n - bisect.bisect_left(times, m) for m in range(int(times[-1]) + 1)]


def km_result(times_events):
    curve = km_curve(times_events)
    n = len(times_events)
    events = sum(1 for _, event in times_events if event)
    median_ci_lower, median_ci_upper = km_median_ci(curve)
    threshold = min_events()
    return {
        "curve": curve,
        "n": n,
        "events": events,
        "median": km_median(curve),
        "median_ci_lower": median_ci_lower,
        "median_ci_upper": median_ci_upper,
        "at_risk_monthly": at_risk_monthly(times_events),
        # Too few events to support conclusions — the UI must flag the curve.
        "low_events": n > 0 and events < threshold,
        "min_events": threshold,
    }


def _risk_tables(groups):
    """
    Yield (n_k, d_k) for each distinct event time across `groups`, where
    n_k[i] is group i's number at risk just before that time and d_k[i] its
    events at that time. Times are bucketed at display precision (0.1 month),
    matching km_curve.
    """
    times  = [sorted(round(t, 1) for t, _ in te) for te in groups]
    deaths = [Counter(round(t, 1) for t, ev in te if ev) for te in groups]
    for t in sorted(set().union(*deaths)):
        yield (
            [len(ts) - bisect.bisect_left(ts, t) for ts in times],
            [d.get(t, 0) for d in deaths],
        )


def log_rank_hr(te1, te2):
    """
    Peto HR and 95% CI for te1 (comparison) vs te2 (reference).
    HR < 1 means te1 has better survival than te2.
    Returns (hr, ci_low, ci_high, p_value) rounded, or None if not computable.
    """
    if not te1 or not te2:
        return None

    O1 = 0.0
    E1 = 0.0
    V  = 0.0

    for (n1, n2), (d1, d2) in _risk_tables([te1, te2]):
        n  = n1 + n2
        d  = d1 + d2
        if n <= 1 or d == 0:
            continue
        O1 += d1
        E1 += n1 * d / n
        if d < n:
            V += n1 * n2 * d * (n - d) / (n * n * (n - 1))

    if V <= 0 or E1 <= 0:
        return None

    log_hr = (O1 - E1) / V
    hr     = math.exp(log_hr)
    se     = 1.0 / math.sqrt(V)
    chi2   = (O1 - E1) ** 2 / V
    p      = float(stats.chi2.sf(chi2, df=1))

    return (
        round(hr,       2),
        round(math.exp(log_hr - _Z95 * se), 2),
        round(math.exp(log_hr + _Z95 * se), 2),
        round(p, 4),
    )


def log_rank_p(groups_te):
    """
    Generalized K-group log-rank test.
    groups_te: list of [(duration_months, event)] lists, one per group.
    Returns p-value (float, 4 dp) or None if not computable (< 2 non-empty groups,
    no events, or singular covariance matrix).
    """
    # Keep only non-empty groups
    groups = [te for te in groups_te if te]
    K = len(groups)
    if K < 2:
        return None

    O = np.zeros(K)
    E = np.zeros(K)
    V = np.zeros((K, K))
    any_events = False

    for n_list, d_list in _risk_tables(groups):
        any_events = True
        n_k = np.array(n_list, dtype=float)
        d_k = np.array(d_list, dtype=float)

        n = n_k.sum()
        d = d_k.sum()

        if n <= 1 or d == 0:
            continue

        O += d_k
        E += n_k * d / n

        factor = d * (n - d) / (n * n * (n - 1))
        for k in range(K):
            for l in range(K):
                if k == l:
                    V[k, l] += n_k[k] * (n - n_k[k]) * factor
                else:
                    V[k, l] += -n_k[k] * n_k[l] * factor

    if not any_events:
        return None

    Z = (O - E)[: K - 1]
    V_red = V[: K - 1, : K - 1]

    try:
        stat = float(Z @ np.linalg.inv(V_red) @ Z)
        if stat < 0:
            return None
        return round(float(stats.chi2.sf(stat, df=K - 1)), 4)
    except (np.linalg.LinAlgError, ValueError):
        return None


def km_comparison(te_comp, te_ref):
    """
    Two-group comparison for display next to a KM chart: Peto hazard ratio
    with 95% CI and log-rank p-value for te_comp vs te_ref (the reference).
    Returns None when not computable. `low_events` flags a comparison in which
    either arm has fewer events than the configured threshold.
    """
    result = log_rank_hr(te_comp, te_ref)
    if result is None:
        return None
    hr, ci_low, ci_high, p = result
    events_comp = sum(1 for _, ev in te_comp if ev)
    events_ref  = sum(1 for _, ev in te_ref if ev)
    threshold = min_events()
    return {
        "hr":                hr,
        "ci_low":            ci_low,
        "ci_high":           ci_high,
        "p_value":           p,
        "n_comparison":      len(te_comp),
        "events_comparison": events_comp,
        "n_reference":       len(te_ref),
        "events_reference":  events_ref,
        "low_events":        min(events_comp, events_ref) < threshold,
        "min_events":        threshold,
    }


def pairwise_hr(labelled_te, reference=None):
    """
    Hazard ratio of every group against one reference group.
    labelled_te: [(label, [(duration_months, event)])].
    reference: label of the reference group; defaults to the first group.
    Returns [{comparison, reference, hr, ci_low, ci_high, p_value, ...}],
    skipping pairs that are not computable.
    """
    groups = [(label, te) for label, te in labelled_te if te]
    if len(groups) < 2:
        return []
    ref_label, ref_te = next(
        ((label, te) for label, te in groups if label == reference), groups[0]
    )
    rows = []
    for label, te in groups:
        if label == ref_label:
            continue
        cmp = km_comparison(te, ref_te)
        if cmp:
            rows.append({"comparison": label, "reference": ref_label, **cmp})
    return rows
