import bisect
import math
from collections import Counter, defaultdict

import numpy as np
from scipy import stats

_Z95 = 1.96
_DEFAULT_MIN_EVENTS = 10
_DEFAULT_MAX_CENSOR_MARKS = 100


def min_events():
    """
    Events threshold below which a KM estimate or comparison is flagged as too
    thin to support conclusions. Configurable via settings.KM_MIN_EVENTS.
    """
    from django.conf import settings

    return getattr(settings, "KM_MIN_EVENTS", _DEFAULT_MIN_EVENTS)


def max_censor_marks():
    """
    Most distinct censoring times a single curve may carry as tick marks.
    Above this the marks merge into a solid bar along the curve and stop
    carrying information, so they are withheld (and the UI says so) rather
    than thinned — a thinned set would misstate where censoring happened.
    Configurable via settings.KM_MAX_CENSOR_MARKS.
    """
    from django.conf import settings

    return getattr(settings, "KM_MAX_CENSOR_MARKS", _DEFAULT_MAX_CENSOR_MARKS)


def _life_table(times_events):
    """
    [(time, events, censored)] per distinct time, ascending. Times are bucketed
    at display precision (0.1 month) so same-month observations merge — float
    arithmetic on days / 30.44 otherwise yields distinct keys for equal times.
    """
    buckets = defaultdict(lambda: [0, 0])
    for t, event in times_events:
        buckets[round(t, 1)][0 if event else 1] += 1
    return [(t, d, c) for t, (d, c) in sorted(buckets.items())]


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

    table     = _life_table(times_events)
    n         = len(times_events)
    at_risk   = n
    survival  = 1.0
    greenwood = 0.0  # running Greenwood variance sum: sum d/(n*(n-d))
    result    = [{"time": 0.0, "survival": 1.0, "at_risk": n,
                  "ci_lower": 1.0, "ci_upper": 1.0}]
    last_time = table[-1][0]

    for t, d, c in table:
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


def censor_times(times_events):
    """Distinct censoring times at display precision (0.1 month), ascending."""
    return sorted({round(t, 1) for t, event in times_events if not event})


def median_follow_up(times_events):
    """
    Median follow-up by the reverse Kaplan-Meier method (Schemper & Smith
    1996): the KM median with the roles swapped, so censoring is the event and
    the endpoint censors. It estimates how long patients would have been
    followed had none of them had the event — unlike the median of observed
    times, it is not dragged down by early events.

    Only meaningful on the overall-survival clock, where censoring means "last
    known alive". On an endpoint that censors for another reason (EFS at the
    end of first line, DOR and TTNT at the next line) the same arithmetic
    measures that reason, not follow-up — so km_result reports it only when
    the caller opts in.

    Returns None when fewer than min_events() patients are censored (one or
    two censored patients would otherwise set the "median" on their own), or
    when the reversed curve never reaches 50%.
    """
    censored = sum(1 for _, event in times_events if not event)
    if censored < min_events():
        return None
    return km_median(km_curve([(t, not event) for t, event in times_events]))


def last_observed_time(times_events):
    """Largest observed time (event or censored) at display precision."""
    return max(round(t, 1) for t, _ in times_events)


def supported_horizon(times_events, min_at_risk=None):
    """
    Latest time (display precision) at which at least `min_at_risk` patients
    are still at risk — the horizon up to which the Kaplan-Meier curve rests
    on more than a handful of patients. min_at_risk defaults to min_events().
    Returns None when the group has fewer patients than that.

    Used as the RMST truncation time instead of the last observed time, which
    a single long-followed patient can move by years.
    """
    k = min_events() if min_at_risk is None else min_at_risk
    if len(times_events) < k:
        return None
    return sorted(round(t, 1) for t, _ in times_events)[-k]


def rmst(times_events, tau):
    """
    Restricted mean survival time: the area under the Kaplan-Meier curve from
    0 to tau, i.e. the mean event-free time over the first tau months.

    Returns (mean, variance), unrounded, or None for an empty group or a tau
    that is not positive or lies beyond the group's last observed time (the KM
    curve is undefined there, so the area would be an extrapolation).

    Variance is the Greenwood plug-in estimator
        sum_j A_j^2 * d_j / (n_j * (n_j - d_j)),  A_j = area under S from t_j to tau,
    over event times t_j <= tau (Klein & Moeschberger; the form used by R's
    survival::survfit and survRM2::rmst2). A step that takes the curve to zero
    has A_j = 0 and contributes nothing.
    """
    if not times_events or not tau > 0 or tau > last_observed_time(times_events):
        return None

    at_risk  = len(times_events)
    survival = 1.0
    steps    = [(0.0, 1.0, 0.0)]  # (time, S from this time on, Greenwood term)
    for t, d, c in _life_table(times_events):
        if t > tau:
            break
        if d > 0:
            survival *= 1 - d / at_risk
            term = d / (at_risk * (at_risk - d)) if at_risk != d else 0.0
            steps.append((t, survival, term))
        at_risk -= d + c

    area     = 0.0   # running area under S from the current step to tau
    variance = 0.0
    end      = tau
    for t, s_from_t, term in reversed(steps):
        area += s_from_t * (end - t)
        variance += area * area * term
        end = t
    return area, variance


def rmst_difference(te_comp, te_ref):
    """
    Difference in restricted mean survival time, te_comp minus te_ref, with a
    95% Wald CI (variances of the two independent arms add). A positive
    difference means te_comp spent longer event-free over the first tau months.

    tau is the latest time at which BOTH arms still have at least min_events()
    patients at risk: the smaller of the two arms' supported horizons. Both
    curves are therefore defined and reasonably supported all the way to tau,
    and one patient with unusually long follow-up cannot stretch the horizon.

    Returns None when either arm has fewer than min_events() patients (no
    supported horizon). The CI is None unless both arms have an estimable
    variance — an arm with no event before tau contributes zero to the
    plug-in variance, and an interval built from the other arm alone would
    understate the uncertainty.
    """
    k = min_events()
    horizon_comp, horizon_ref = supported_horizon(te_comp, k), supported_horizon(te_ref, k)
    if horizon_comp is None or horizon_ref is None:
        return None
    tau = min(horizon_comp, horizon_ref)
    comp, ref = rmst(te_comp, tau), rmst(te_ref, tau)
    if comp is None or ref is None:
        return None
    diff      = comp[0] - ref[0]
    estimable = comp[1] > 0 and ref[1] > 0
    half      = _Z95 * math.sqrt(comp[1] + ref[1])
    return {
        "tau":         tau,
        "min_at_risk": k,
        "comparison":  round(comp[0], 2),
        "reference":   round(ref[0], 2),
        "difference":  round(diff, 2),
        "ci_low":      round(diff - half, 2) if estimable else None,
        "ci_high":     round(diff + half, 2) if estimable else None,
    }


def km_result(times_events, follow_up=False):
    """
    Curve plus the statistics every KM chart shows with it.

    follow_up: also report `median_follow_up` (reverse Kaplan-Meier). Pass
    True only for curves on the overall-survival clock — see median_follow_up.
    """
    curve = km_curve(times_events)
    n = len(times_events)
    events = sum(1 for _, event in times_events if event)
    median_ci_lower, median_ci_upper = km_median_ci(curve)
    threshold = min_events()
    marks = censor_times(times_events)
    marks_limit = max_censor_marks()
    result = {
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
        # Tick marks for censored patients. None = withheld because the curve
        # has more distinct censoring times than the chart can show legibly.
        "censor_times": marks if len(marks) <= marks_limit else None,
        "max_censor_marks": marks_limit,
    }
    if follow_up:
        result["median_follow_up"] = median_follow_up(times_events)
    return result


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


# |log HR| beyond this (HR > 1000x in either direction) means the likelihood is
# monotone or the data cannot support a finite estimate — report "not estimable".
_MAX_ABS_LOG_HR = math.log(1000)


def _cox_binary(tables):
    """
    Maximum partial-likelihood estimate of the log hazard ratio for a single
    binary covariate (Cox model, Breslow handling of ties), by Newton-Raphson.
    tables: [(n1, n2, d1, d2)] per distinct event time — at risk and events in
    the comparison (1) and reference (2) groups.
    Returns (log_hr, se) or None when no finite estimate exists: one group has
    no events (monotone likelihood), the groups never overlap in follow-up, or
    the iteration does not converge.
    """
    beta = 0.0
    for _ in range(50):
        w = math.exp(beta)
        score = 0.0
        info  = 0.0
        for n1, n2, d1, d2 in tables:
            p1 = n1 * w / (n1 * w + n2)   # comparison group's share of the hazard
            d  = d1 + d2
            score += d1 - d * p1
            info  += d * p1 * (1 - p1)
        if info <= 0:
            return None
        # Damped Newton step: the log partial likelihood is concave, but an
        # undamped first step can overshoot wildly when the arms are unequal.
        step = max(-1.0, min(1.0, score / info))
        beta += step
        if abs(beta) > _MAX_ABS_LOG_HR:
            return None
        if abs(step) < 1e-9:
            return beta, 1.0 / math.sqrt(info)
    return None


def log_rank_hr(te1, te2):
    """
    Hazard ratio with 95% CI and log-rank p for te1 (comparison) vs te2 (reference).

    The HR is the univariate Cox estimate (Breslow ties) with a Wald interval;
    the p-value is the log-rank (score) test. The Cox estimate is used rather
    than the Peto one-step approximation exp((O-E)/V) because the latter is
    badly biased — and can overflow — when the arms are very unequal in size,
    which is the normal case for a narrow cohort against a whole population.

    HR < 1 means te1 has better survival than te2.
    Returns (hr, ci_low, ci_high, p_value) rounded, or None if not estimable.
    """
    if not te1 or not te2:
        return None

    O1 = 0.0
    E1 = 0.0
    V  = 0.0
    tables = []

    for (n1, n2), (d1, d2) in _risk_tables([te1, te2]):
        n  = n1 + n2
        d  = d1 + d2
        if n <= 1 or d == 0:
            continue
        tables.append((n1, n2, d1, d2))
        O1 += d1
        E1 += n1 * d / n
        if d < n:
            V += n1 * n2 * d * (n - d) / (n * n * (n - 1))

    if V <= 0 or E1 <= 0:
        return None

    cox = _cox_binary(tables)
    if cox is None:
        return None
    log_hr, se = cox

    chi2 = (O1 - E1) ** 2 / V
    p    = float(stats.chi2.sf(chi2, df=1))

    return (
        round(math.exp(log_hr), 2),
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
    Two-group comparison for display next to a KM chart: Cox hazard ratio
    with 95% CI and log-rank p-value for te_comp vs te_ref (the reference),
    plus the difference in restricted mean survival time (see rmst_difference).
    Returns None when the hazard ratio is not estimable. `low_events` flags a comparison in which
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
        "rmst":              rmst_difference(te_comp, te_ref),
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
    # Track the reference by position: labels are display strings and two
    # distinct groups can share one.
    ref_idx = next((i for i, (label, _) in enumerate(groups) if label == reference), 0)
    ref_label, ref_te = groups[ref_idx]
    rows = []
    for i, (label, te) in enumerate(groups):
        if i == ref_idx:
            continue
        cmp = km_comparison(te, ref_te)
        if cmp:
            rows.append({"comparison": label, "reference": ref_label, **cmp})
    return rows
