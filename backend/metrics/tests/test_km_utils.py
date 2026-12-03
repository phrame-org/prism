import pytest
from metrics.services.km_utils import (
    at_risk_monthly,
    censor_times,
    km_comparison,
    km_curve,
    km_median_ci,
    km_result,
    log_rank_hr,
    log_rank_p,
    median_follow_up,
    pairwise_hr,
    rmst,
    rmst_difference,
    supported_horizon,
)


def test_all_censored_curve_preserves_observed_follow_up():
    result = km_result([(6.0, False), (12.0, False), (24.0, False)])
    assert result["n"] == 3
    assert result["events"] == 0
    assert result["median"] is None
    assert [p["time"] for p in result["curve"]] == [0.0, 24.0]
    assert all(p["survival"] == 1.0 for p in result["curve"])
    assert result["curve"][-1]["at_risk"] == 1


def test_curve_extends_to_final_censor_without_changing_estimate():
    result = km_result([(6.0, True), (12.0, False), (24.0, False)])
    assert result["events"] == 1
    event, final = result["curve"][1:]
    assert final["time"] == 24.0
    assert final["at_risk"] == 1
    for key in ("survival", "ci_lower", "ci_upper"):
        assert final[key] == event[key]


def test_final_event_and_censor_share_one_curve_point():
    result = km_result([(6.0, False), (12.0, True), (12.0, False)])
    assert [p["time"] for p in result["curve"]] == [0.0, 12.0]
    assert result["curve"][-1]["at_risk"] == 2
    assert result["curve"][-1]["survival"] == 0.5
    assert result["median"] == 12.0


# ---------------------------------------------------------------------------
# km_curve — confidence interval fields
# ---------------------------------------------------------------------------

def test_km_curve_ci_fields_present():
    te = [(6.0, True), (12.0, True), (24.0, False)]
    curve = km_curve(te)
    assert curve, "curve should not be empty"
    for pt in curve:
        assert "ci_lower" in pt, f"ci_lower missing at t={pt['time']}"
        assert "ci_upper" in pt, f"ci_upper missing at t={pt['time']}"


def test_km_curve_ci_in_unit_interval():
    te = [(6.0, True), (12.0, True), (18.0, False), (24.0, True)]
    curve = km_curve(te)
    for pt in curve:
        assert 0 <= pt["ci_lower"] <= 1, f"ci_lower={pt['ci_lower']} out of [0,1]"
        assert 0 <= pt["ci_upper"] <= 1, f"ci_upper={pt['ci_upper']} out of [0,1]"


def test_km_curve_ci_ordering():
    te = [(6.0, True), (12.0, True), (24.0, False)]
    curve = km_curve(te)
    for pt in curve:
        assert pt["ci_lower"] <= pt["survival"], (
            f"ci_lower={pt['ci_lower']} > survival={pt['survival']}"
        )
        assert pt["survival"] <= pt["ci_upper"], (
            f"survival={pt['survival']} > ci_upper={pt['ci_upper']}"
        )


def test_km_curve_ci_empty_input():
    assert km_curve([]) == []


def test_km_curve_ci_single_event_no_crash():
    """n == d at the single event — Greenwood skip must not crash."""
    te = [(12.0, True)]
    curve = km_curve(te)
    for pt in curve:
        assert "ci_lower" in pt
        assert "ci_upper" in pt
        assert 0 <= pt["ci_lower"] <= 1
        assert 0 <= pt["ci_upper"] <= 1


def test_km_curve_initial_point_ci_ones():
    te = [(6.0, True)]
    curve = km_curve(te)
    assert curve[0]["ci_lower"] == 1.0
    assert curve[0]["ci_upper"] == 1.0


# ---------------------------------------------------------------------------
# log_rank_p
# ---------------------------------------------------------------------------

def test_log_rank_p_single_group_returns_none():
    te = [(6.0, True), (12.0, True), (24.0, False)]
    assert log_rank_p([te]) is None


def test_log_rank_p_no_groups_returns_none():
    assert log_rank_p([]) is None


def test_log_rank_p_all_empty_groups_returns_none():
    assert log_rank_p([[], []]) is None


def test_log_rank_p_one_non_empty_group_returns_none():
    te = [(6.0, True), (12.0, True)]
    assert log_rank_p([te, []]) is None


def test_log_rank_p_identical_groups_high_pvalue():
    """Two identical groups → no difference → large p-value."""
    te = [(6.0, True), (12.0, True), (18.0, False), (24.0, True)]
    p = log_rank_p([te[:], te[:]])
    assert p is not None
    assert p > 0.05, f"Expected high p-value for identical groups, got {p}"


def test_log_rank_p_well_separated_groups_small_pvalue():
    """All early events vs. all late events → strong separation → small p-value."""
    group_a = [(2.0, True), (3.0, True), (4.0, True), (5.0, True)]
    group_b = [(20.0, True), (22.0, True), (24.0, True), (26.0, True)]
    p = log_rank_p([group_a, group_b])
    assert p is not None
    assert p < 0.05, f"Expected small p-value for well-separated groups, got {p}"


def test_log_rank_p_returns_float_or_none():
    te_a = [(6.0, True), (12.0, True)]
    te_b = [(8.0, True), (14.0, False)]
    result = log_rank_p([te_a, te_b])
    assert result is None or (isinstance(result, float) and 0.0 <= result <= 1.0)


# ---------------------------------------------------------------------------
# Log-log confidence bands, median CI, number at risk, thin-cohort flag
# ---------------------------------------------------------------------------

# Freireich 6-MP arm (remission weeks; True = relapse). The standard textbook KM
# dataset — reference values below are R survfit(conf.type="log-log") /
# SAS LIFETEST output.
_SIX_MP = [
    (6, True), (6, True), (6, True), (6, False), (7, True), (9, False),
    (10, True), (10, False), (11, False), (13, True), (16, True), (17, False),
    (19, False), (20, False), (22, True), (23, True), (25, False), (32, False),
    (32, False), (34, False), (35, False),
]
_SIX_MP = [(float(t), e) for t, e in _SIX_MP]


def test_loglog_ci_matches_published_reference_values():
    by_time = {p["time"]: p for p in km_curve(_SIX_MP)}
    expected = {
        6.0:  (0.8571, 0.6197, 0.9516),
        7.0:  (0.8067, 0.5631, 0.9228),
        13.0: (0.6902, 0.4316, 0.8491),
        23.0: (0.4482, 0.1881, 0.6801),
    }
    for t, (s, lo, hi) in expected.items():
        assert by_time[t]["survival"] == pytest.approx(s, abs=5e-4)
        assert by_time[t]["ci_lower"] == pytest.approx(lo, abs=5e-4)
        assert by_time[t]["ci_upper"] == pytest.approx(hi, abs=5e-4)


def test_loglog_ci_is_asymmetric_and_never_needs_clamping():
    """A Wald interval at S=0.9 with n=10 would exceed 1.0; log-log cannot."""
    te = [(1.0, True)] + [(float(t), False) for t in range(2, 11)]
    pt = km_curve(te)[1]
    assert pt["survival"] == 0.9
    assert pt["ci_upper"] < 1.0
    assert pt["survival"] - pt["ci_lower"] > pt["ci_upper"] - pt["survival"]


def test_small_cohort_band_is_wider_than_large_cohort_band():
    small = [(6.0, True), (12.0, False), (12.0, False), (12.0, False)]
    large = small * 25
    width = lambda te: (lambda p: p["ci_upper"] - p["ci_lower"])(km_curve(te)[1])
    assert width(small) > 4 * width(large)


def test_band_does_not_collapse_when_curve_reaches_zero():
    """S = 0 has no Greenwood variance — the band must not shrink to [0, 0]."""
    curve = km_curve([(3.0, True), (6.0, True), (9.0, True)])
    last = curve[-1]
    assert last["survival"] == 0.0
    assert last["ci_lower"] == 0.0
    assert last["ci_upper"] == curve[-2]["ci_upper"] > 0


def test_single_patient_event_band_spans_everything():
    curve = km_curve([(12.0, True)])
    assert (curve[-1]["ci_lower"], curve[-1]["ci_upper"]) == (0.0, 1.0)


def test_median_ci_brookmeyer_crowley():
    result = km_result(_SIX_MP)
    assert result["median"] == 23.0
    assert result["median_ci_lower"] == 13.0
    assert result["median_ci_upper"] is None  # upper band never reaches 0.5


def test_median_ci_both_limits_when_bands_cross_half():
    te = [(float(t), True) for t in range(1, 41)]
    result = km_result(te)
    assert result["median_ci_lower"] < result["median"] < result["median_ci_upper"]


def test_median_ci_empty_curve():
    assert km_median_ci([]) == (None, None)
    result = km_result([])
    assert result["median_ci_lower"] is None and result["median_ci_upper"] is None


def test_at_risk_monthly_counts_subjects_still_under_observation():
    te = [(0.5, True), (2.0, False), (2.4, True), (5.0, False)]
    # month:              0  1  2  3  4  5
    assert at_risk_monthly(te) == [4, 3, 3, 1, 1, 1]
    assert at_risk_monthly([]) == []


def test_at_risk_monthly_in_km_result_starts_at_n():
    result = km_result(_SIX_MP)
    assert result["at_risk_monthly"][0] == result["n"] == 21
    assert result["at_risk_monthly"][6] == 21   # all still at risk at t = 6
    assert result["at_risk_monthly"][7] == 17   # 3 events + 1 censor at t = 6
    assert len(result["at_risk_monthly"]) == 36


def test_low_events_flag_uses_configured_threshold(settings):
    assert km_result(_SIX_MP)["events"] == 9
    assert km_result(_SIX_MP)["low_events"] is True       # default threshold 10
    assert km_result(_SIX_MP)["min_events"] == 10
    settings.KM_MIN_EVENTS = 5
    assert km_result(_SIX_MP)["low_events"] is False
    assert km_result(_SIX_MP)["min_events"] == 5


def test_large_cohort_with_no_events_is_still_flagged():
    result = km_result([(float(t % 60 + 1), False) for t in range(500)])
    assert result["low_events"] is True


def test_empty_cohort_is_not_flagged():
    assert km_result([])["low_events"] is False


# ---------------------------------------------------------------------------
# Two-group comparison: log-rank p + hazard ratio
# ---------------------------------------------------------------------------

_PLACEBO = [(float(t), True) for t in
            (1, 1, 2, 2, 3, 4, 4, 5, 5, 8, 8, 8, 8, 11, 11, 12, 12, 15, 17, 22, 23)]


def test_log_rank_matches_published_reference_value():
    """6-MP vs placebo: log-rank chi-square = 16.79 on 1 df (p ~ 4e-5)."""
    hr, ci_low, ci_high, p = log_rank_hr(_SIX_MP, _PLACEBO)
    assert p == pytest.approx(0.0, abs=1e-4)
    assert hr < 1 and ci_high < 1          # 6-MP is protective
    assert ci_low < hr < ci_high
    assert log_rank_p([_SIX_MP, _PLACEBO]) == p


def test_hazard_ratio_matches_published_cox_estimate():
    """Placebo vs 6-MP, Cox with Breslow ties: coef 1.509, HR 4.52 (2.03-10.09)."""
    hr, ci_low, ci_high, _ = log_rank_hr(_PLACEBO, _SIX_MP)
    assert (hr, ci_low, ci_high) == (4.52, 2.03, 10.09)
    hr, ci_low, ci_high, _ = log_rank_hr(_SIX_MP, _PLACEBO)
    assert (hr, ci_low, ci_high) == (0.22, 0.10, 0.49)


def test_hazard_ratio_is_stable_for_very_unequal_arms():
    """A 4-patient arm against 3000: finite, sane, and wide."""
    import random
    rng = random.Random(1)
    rest = [(rng.uniform(1, 120), rng.random() < 0.4) for _ in range(3000)]
    hr, ci_low, ci_high, _ = log_rank_hr([(30.0, True), (50.0, False), (70.0, True), (90.0, False)], rest)
    assert 0.5 < hr < 5
    assert ci_low < 1 < ci_high
    assert ci_high / ci_low > 5


def test_hazard_ratio_not_estimable_instead_of_overflowing():
    import random
    rng = random.Random(1)
    rest = [(rng.uniform(1, 120), rng.random() < 0.4) for _ in range(3000)]
    # Every cohort event precedes everything in the reference arm: no finite MLE
    assert log_rank_hr([(0.1, True)], rest) is None
    assert log_rank_hr([(0.1, True), (0.2, True), (0.3, True)], rest) is None
    assert km_comparison([(0.1, True)], rest) is None


def test_hazard_ratio_not_estimable_when_an_arm_has_no_events():
    censored = [(float(t), False) for t in range(5, 25)]
    assert log_rank_hr(censored, _PLACEBO) is None
    assert log_rank_hr(_PLACEBO, censored) is None


def test_km_comparison_reports_counts_and_thin_flag():
    cmp = km_comparison(_SIX_MP, _PLACEBO)
    assert cmp["n_comparison"] == 21 and cmp["events_comparison"] == 9
    assert cmp["n_reference"] == 21 and cmp["events_reference"] == 21
    assert cmp["low_events"] is True       # 9 events in the 6-MP arm < 10
    assert cmp["min_events"] == 10
    assert cmp["ci_low"] < cmp["hr"] < cmp["ci_high"]


def test_km_comparison_not_flagged_when_both_arms_have_enough_events(settings):
    settings.KM_MIN_EVENTS = 9
    assert km_comparison(_SIX_MP, _PLACEBO)["low_events"] is False


def test_km_comparison_none_when_not_computable():
    assert km_comparison([], _PLACEBO) is None
    assert km_comparison(_SIX_MP, []) is None
    censored = [(6.0, False), (12.0, False)]
    assert km_comparison(censored, censored) is None  # no events at all


def test_pairwise_hr_defaults_to_first_group_as_reference():
    rows = pairwise_hr([("A", _PLACEBO), ("B", _SIX_MP), ("C", _PLACEBO[:10])])
    assert [(r["comparison"], r["reference"]) for r in rows] == [("B", "A"), ("C", "A")]
    assert rows[0]["hr"] < 1


def test_pairwise_hr_honours_named_reference():
    rows = pairwise_hr([("High Risk", _PLACEBO), ("Standard Risk", _SIX_MP)],
                       reference="Standard Risk")
    assert len(rows) == 1
    assert (rows[0]["comparison"], rows[0]["reference"]) == ("High Risk", "Standard Risk")
    assert rows[0]["hr"] > 1


def test_pairwise_hr_falls_back_when_reference_group_has_no_data():
    rows = pairwise_hr([("A", _PLACEBO), ("B", _SIX_MP), ("Ref", [])], reference="Ref")
    assert [(r["comparison"], r["reference"]) for r in rows] == [("B", "A")]


def test_pairwise_hr_keeps_groups_that_share_the_reference_label():
    """Labels are display strings; two distinct groups can collide on one."""
    rows = pairwise_hr([("BR → R", _PLACEBO), ("BR → R", _SIX_MP), ("X", _PLACEBO[:10])])
    assert [r["comparison"] for r in rows] == ["BR → R", "X"]


def test_pairwise_hr_needs_two_groups():
    assert pairwise_hr([("A", _PLACEBO)]) == []
    assert pairwise_hr([("A", _PLACEBO), ("B", [])]) == []
    assert pairwise_hr([]) == []


# ---------------------------------------------------------------------------
# Censoring tick marks
# ---------------------------------------------------------------------------

def test_censor_times_are_the_distinct_censoring_times_in_order():
    assert censor_times(_SIX_MP) == [6.0, 9.0, 10.0, 11.0, 17.0, 19.0, 20.0, 25.0, 32.0, 34.0, 35.0]
    assert km_result(_SIX_MP)["censor_times"] == censor_times(_SIX_MP)


def test_censor_times_merge_at_display_precision():
    """12.04 and 11.96 months are the same 0.1-month bucket as the curve uses."""
    te = [(12.04, False), (11.96, False), (12.0, True), (3.33, False)]
    assert censor_times(te) == [3.3, 12.0]


def test_no_censoring_gives_an_empty_list_not_a_withheld_marker():
    result = km_result(_PLACEBO)
    assert result["censor_times"] == []


def test_censor_marks_are_withheld_above_the_limit_not_thinned(settings):
    """A 900-patient curve must not be drawn under a solid bar of ticks."""
    te = [(1 + i * 0.1, i % 3 == 0) for i in range(900)]     # 600 distinct censor times
    result = km_result(te)
    assert result["censor_times"] is None
    assert result["max_censor_marks"] == 100
    assert result["n"] - result["events"] == 600              # the count is still derivable

    settings.KM_MAX_CENSOR_MARKS = 600
    assert len(km_result(te)["censor_times"]) == 600


def test_many_patients_censored_at_few_times_still_get_marks():
    """The limit is on distinct marks, not on censored patients."""
    te = [(float(6 * (i % 10 + 1)), False) for i in range(900)] + [(5.0, True)]
    assert km_result(te)["censor_times"] == [float(6 * k) for k in range(1, 11)]


def test_censor_marks_empty_cohort():
    assert km_result([])["censor_times"] == []


# ---------------------------------------------------------------------------
# Median follow-up (reverse Kaplan-Meier)
# ---------------------------------------------------------------------------

def _scipy_km(times_events):
    """Independent KM estimate: [(time, S(time))] from scipy.stats.ecdf."""
    from scipy import stats
    sf = stats.ecdf(stats.CensoredData(
        uncensored=[t for t, ev in times_events if ev],
        right=[t for t, ev in times_events if not ev],
    )).sf
    return list(zip((float(q) for q in sf.quantiles), (float(p) for p in sf.probabilities)))


def test_median_follow_up_matches_hand_and_scipy_reverse_km():
    """
    6-MP arm, censoring as the event. By hand the reversed curve is
    20/21 * 15/16 * 14/15 * 12/13 * 9/10 * 8/9 * 7/8 = 0.538 after t = 20
    and * 4/5 = 0.431 at t = 25, so the median follow-up is 25 weeks.
    """
    assert median_follow_up(_SIX_MP) == 25.0
    assert km_result(_SIX_MP, follow_up=True)["median_follow_up"] == 25.0

    reversed_km = _scipy_km([(t, not ev) for t, ev in _SIX_MP])
    assert next(t for t, s in reversed_km if s <= 0.5) == 25.0
    ours = {p["time"]: p["survival"] for p in km_curve([(t, not ev) for t, ev in _SIX_MP])}
    for t, s in reversed_km:
        if t in ours:
            assert ours[t] == pytest.approx(s, abs=1e-4)


def test_median_follow_up_is_reported_only_when_the_caller_opts_in():
    """Reverse KM is follow-up only on the overall-survival clock. On EFS it
    would be first-line duration, on DOR / TTNT time to the next line — so a
    curve gets the field only when its service asks for it."""
    assert "median_follow_up" not in km_result(_SIX_MP)
    assert "median_follow_up" not in km_result([])
    assert km_result([], follow_up=True)["median_follow_up"] is None


def test_median_follow_up_exceeds_median_observed_time_when_events_come_early():
    """The point of reverse KM: early deaths must not shorten 'follow-up'."""
    te = [(float(t), True) for t in range(1, 11)] + [(float(t), False) for t in range(30, 41)]
    observed_median = sorted(t for t, _ in te)[len(te) // 2]
    assert observed_median == 30.0
    assert median_follow_up(te) == 35.0


def test_median_follow_up_needs_enough_censored_patients(settings):
    """Regression: 20 deaths and one patient censored at 40 months used to
    report 'median follow-up 40.0 mo' — one patient's follow-up, not a median."""
    te = [(float(t), True) for t in range(1, 21)] + [(40.0, False)]
    assert median_follow_up(te) is None
    assert km_result(te, follow_up=True)["median_follow_up"] is None

    # 12 patients are censored in the 6-MP arm: enough at the default of 10 ...
    assert median_follow_up(_SIX_MP) == 25.0
    settings.KM_MIN_EVENTS = 13
    assert median_follow_up(_SIX_MP) is None          # ... not at 13

    # The guard is what withheld the one-patient value, not the arithmetic
    settings.KM_MIN_EVENTS = 1
    assert median_follow_up(te) == 40.0


def test_median_follow_up_not_estimable_cases():
    assert median_follow_up(_PLACEBO) is None                 # everyone had the event
    assert median_follow_up([]) is None
    # Ten censored early, forty events later: the reversed curve never falls to 50%.
    te = [(1.0 + i / 10, False) for i in range(10)] + [(float(t), True) for t in range(5, 45)]
    assert median_follow_up(te) is None


def test_median_follow_up_all_censored_is_the_median_of_observed_times():
    assert median_follow_up([(float(t), False) for t in range(1, 13)]) == 6.0


# ---------------------------------------------------------------------------
# Restricted mean survival time
# ---------------------------------------------------------------------------

def _scipy_rmst(times_events, tau):
    """Independent RMST: step-integrate scipy's KM survival function to tau."""
    knots = [(0.0, 1.0)] + [(t, s) for t, s in _scipy_km(times_events) if t <= tau]
    ends = [t for t, _ in knots[1:]] + [tau]
    return sum(s * (end - t) for (t, s), end in zip(knots, ends))


def test_rmst_matches_published_reference_values():
    """
    Placebo arm of the 6-MP trial, R survival::survfit with print.rmean=TRUE:
    rmean 8.67, se(rmean) 1.38, "restricted mean with upper limit = 23"
    (Diez, "Survival Analysis in R", OpenIntro 2013, drug6mp example).
    """
    mean, variance = rmst(_PLACEBO, 23.0)
    assert round(mean, 2) == 8.67
    assert round(variance ** 0.5, 2) == 1.38


def test_rmst_without_censoring_is_the_sample_mean():
    """No censoring and tau at the last event: the area is the plain mean and
    the variance is sum((x - mean)^2) / n^2 — an exact closed form."""
    times = [t for t, _ in _PLACEBO]
    n = len(times)
    mean, variance = rmst(_PLACEBO, 23.0)
    assert mean == pytest.approx(sum(times) / n)                           # 182 / 21
    assert variance == pytest.approx(sum((t - sum(times) / n) ** 2 for t in times) / n ** 2)


def test_rmst_with_censoring_matches_hand_and_scipy_calculation():
    """
    6-MP arm to tau = 35. KM steps 0.857, 0.807, 0.753, 0.690, 0.627, 0.538,
    0.448 at t = 6, 7, 10, 13, 16, 22, 23 give the area
    6 + 0.857 + 3(0.807) + 3(0.753) + 3(0.690) + 6(0.627) + 0.538 + 12(0.448) = 23.29.
    """
    mean, variance = rmst(_SIX_MP, 35.0)
    assert round(mean, 2) == 23.29
    assert round(variance ** 0.5, 2) == 2.83
    for te, tau in ((_SIX_MP, 35.0), (_SIX_MP, 23.0), (_SIX_MP, 12.5), (_SIX_MP, 8.0),
                    (_PLACEBO, 10.0), (_PLACEBO, 8.0)):
        assert rmst(te, tau)[0] == pytest.approx(_scipy_rmst(te, tau))


def test_rmst_standard_error_agrees_with_the_bootstrap():
    """The Greenwood plug-in SE against a resampling estimate that shares no code path."""
    import random
    rng = random.Random(0)
    tau = 23.0
    means = []
    for _ in range(4000):
        estimate = rmst([rng.choice(_SIX_MP) for _ in _SIX_MP], tau)
        if estimate:                          # resamples whose follow-up stops short of tau
            means.append(estimate[0])
    centre = sum(means) / len(means)
    bootstrap_se = (sum((m - centre) ** 2 for m in means) / (len(means) - 1)) ** 0.5
    assert rmst(_SIX_MP, tau)[1] ** 0.5 == pytest.approx(bootstrap_se, rel=0.05)


def test_rmst_with_no_events_has_zero_plug_in_variance():
    """Nobody had the event before tau: the mean is the whole window and the
    plug-in variance is 0 — which callers must read as 'not estimable'."""
    assert rmst([(6.0, False), (12.0, False), (24.0, False)], 24.0) == (24.0, 0.0)
    assert rmst([(12.0, True)], 12.0) == (12.0, 0.0)          # single patient


def test_rmst_refuses_to_extrapolate_past_follow_up():
    assert rmst(_PLACEBO, 23.1) is None
    assert rmst(_PLACEBO, 0) is None
    assert rmst([], 12.0) is None


def test_per_curve_rmst_is_not_reported():
    """Each curve would carry its own horizon, putting non-comparable numbers
    side by side in a legend. RMST is reported only as a difference, where the
    horizon is common to both arms by construction."""
    assert "rmst" not in km_result(_SIX_MP)
    assert "rmst" not in km_result(_SIX_MP, follow_up=True)


# --- supported horizon -------------------------------------------------------

def _at_risk(times_events, t):
    return sum(1 for time, _ in times_events if round(time, 1) >= t)


def test_supported_horizon_is_the_last_time_with_enough_patients_at_risk():
    assert supported_horizon(_SIX_MP) == 17.0
    assert _at_risk(_SIX_MP, 17.0) == 10 and _at_risk(_SIX_MP, 19.0) == 9
    assert supported_horizon(_PLACEBO) == 8.0
    assert _at_risk(_PLACEBO, 8.0) == 12 and _at_risk(_PLACEBO, 11.0) == 8   # ties at 8

    assert supported_horizon(_SIX_MP, min_at_risk=1) == 35.0                  # last observed time
    assert supported_horizon(_SIX_MP, min_at_risk=21) == 6.0


def test_supported_horizon_follows_the_configured_threshold(settings):
    settings.KM_MIN_EVENTS = 5
    assert supported_horizon(_SIX_MP) == 25.0
    assert _at_risk(_SIX_MP, 25.0) == 5


def test_supported_horizon_none_for_a_group_smaller_than_the_threshold():
    assert supported_horizon(_SIX_MP[:9]) is None
    assert supported_horizon([]) is None
    assert supported_horizon(_SIX_MP[:10]) is not None


def _mostly_short_follow_up(outlier_time):
    """49 patients observed within 24 months plus one censored at `outlier_time`."""
    te = [(0.5 * i, i % 3 == 0) for i in range(1, 49)] + [(24.0, False)]
    return te + [(outlier_time, False)]


def test_one_long_followed_patient_does_not_set_the_horizon():
    """Regression: with tau at the last observed time, moving one censored
    patient from 120 to 25 months changed the RMST from 55.9 to 18.4."""
    late, near = _mostly_short_follow_up(120.0), _mostly_short_follow_up(25.0)
    assert supported_horizon(late) == supported_horizon(near) == 20.5
    assert _at_risk(late, 20.5) == 10

    reference = [(float(t), t % 2 == 0) for t in range(1, 121)]
    with_late, with_near = rmst_difference(late, reference), rmst_difference(near, reference)
    assert with_late == with_near
    assert with_late["tau"] == 20.5
    # ... and the estimate is the area to 20.5 months, nowhere near 55.9
    assert with_late["comparison"] == round(_scipy_rmst(late, 20.5), 2) < 20.5


# --- RMST difference ---------------------------------------------------------

def test_rmst_difference_horizon_is_where_both_arms_still_have_patients_at_risk():
    """
    6-MP has >= 10 at risk until week 17, placebo until week 8: tau = 8.
    By hand: 6-MP 6 + 0.857 + 0.807 = 7.66; placebo (no censoring)
    1 + (19 + 17 + 16 + 14 + 3 * 12) / 21 = 5.86.
    """
    diff = rmst_difference(_SIX_MP, _PLACEBO)
    assert diff["tau"] == 8.0
    assert diff["min_at_risk"] == 10
    assert diff["comparison"] == round(_scipy_rmst(_SIX_MP, 8.0), 2) == 7.66
    assert diff["reference"] == round(_scipy_rmst(_PLACEBO, 8.0), 2) == 5.86
    assert diff["difference"] == 1.81
    exact = rmst(_SIX_MP, 8.0)[0] - rmst(_PLACEBO, 8.0)[0]
    half = 1.96 * (rmst(_SIX_MP, 8.0)[1] + rmst(_PLACEBO, 8.0)[1]) ** 0.5
    assert (diff["ci_low"], diff["ci_high"]) == (round(exact - half, 2), round(exact + half, 2))
    assert diff["ci_low"] > 0                      # 6-MP ahead even over 8 weeks


def test_rmst_difference_over_the_full_follow_up_matches_the_reference_values(settings):
    """With a threshold of 1 the horizon is the shorter arm's last observed
    time (23): 17.91 - 8.67, both arms checked against scipy / published R."""
    settings.KM_MIN_EVENTS = 1
    diff = rmst_difference(_SIX_MP, _PLACEBO)
    assert diff["tau"] == 23.0 and diff["min_at_risk"] == 1
    assert diff["comparison"] == round(_scipy_rmst(_SIX_MP, 23.0), 2) == 17.91
    assert diff["reference"] == 8.67
    assert diff["difference"] == 9.24
    # Wald interval on independent arms: sqrt(1.5532^2 + 1.3774^2) = 2.076
    se = (rmst(_SIX_MP, 23.0)[1] + rmst(_PLACEBO, 23.0)[1]) ** 0.5
    assert se == pytest.approx(2.076, abs=1e-3)
    assert (diff["ci_low"], diff["ci_high"]) == (5.17, 13.31)


def test_rmst_difference_is_antisymmetric():
    forward, backward = rmst_difference(_SIX_MP, _PLACEBO), rmst_difference(_PLACEBO, _SIX_MP)
    assert backward["difference"] == -forward["difference"]
    assert (backward["ci_low"], backward["ci_high"]) == (-forward["ci_high"], -forward["ci_low"])
    assert backward["tau"] == forward["tau"]


def test_rmst_difference_of_identical_arms_is_zero_and_ci_spans_it():
    diff = rmst_difference(_SIX_MP, list(_SIX_MP))
    assert diff["difference"] == 0
    assert diff["ci_low"] < 0 < diff["ci_high"]


def test_rmst_difference_not_reported_for_an_arm_too_small_to_support_a_horizon():
    """Regression: one patient against 300 printed '+0.19 mo (0.10 to 0.28)' —
    a confident interval from an arm that contributed no variance at all."""
    import random
    rng = random.Random(7)
    many = [(rng.uniform(1, 60), rng.random() < 0.5) for _ in range(300)]
    assert rmst_difference([(30.0, False)], many) is None
    assert rmst_difference(many, [(30.0, True)]) is None
    assert rmst_difference(_SIX_MP[:9], many) is None            # 9 patients < 10
    assert rmst_difference([], many) is None
    assert rmst_difference(many, []) is None


def test_rmst_difference_gives_no_interval_unless_both_arms_have_variance():
    """An arm with no event before tau adds zero to the plug-in variance; the
    interval would then describe the other arm's uncertainty only."""
    event_free = [(float(t), False) for t in range(20, 32)]       # 12 patients, no events
    diff = rmst_difference(event_free, _SIX_MP)
    assert diff["tau"] == 17.0
    assert diff["comparison"] == 17.0                             # the whole window
    assert diff["difference"] == round(17.0 - _scipy_rmst(_SIX_MP, 17.0), 2)
    assert diff["ci_low"] is None and diff["ci_high"] is None

    reverse = rmst_difference(_SIX_MP, event_free)
    assert reverse["ci_low"] is None and reverse["ci_high"] is None
    both_event_free = rmst_difference(event_free, list(event_free))
    assert both_event_free["difference"] == 0 and both_event_free["ci_low"] is None


def test_km_comparison_carries_the_rmst_difference():
    cmp = km_comparison(_SIX_MP, _PLACEBO)
    assert cmp["rmst"] == rmst_difference(_SIX_MP, _PLACEBO)
    rows = pairwise_hr([("Placebo", _PLACEBO), ("6-MP", _SIX_MP)])
    assert rows[0]["rmst"]["difference"] == 1.81


def test_km_comparison_keeps_the_hazard_ratio_when_rmst_has_no_horizon():
    small = _SIX_MP[:9]                                           # 9 patients, 4 events
    cmp = km_comparison(small, _PLACEBO)
    assert cmp is not None and cmp["hr"] < 1
    assert cmp["rmst"] is None


def test_km_curve_is_unchanged_by_the_shared_life_table():
    """Regression guard for the refactor: 6-MP KM estimates at each event time."""
    curve = {p["time"]: (p["survival"], p["at_risk"]) for p in km_curve(_SIX_MP)}
    assert curve[6.0] == (0.8571, 21)
    assert curve[7.0] == (0.8067, 17)
    assert curve[10.0] == (0.7529, 15)
    assert curve[13.0] == (0.6902, 12)
    assert curve[16.0] == (0.6275, 11)
    assert curve[22.0] == (0.5378, 7)
    assert curve[23.0] == (0.4482, 6)
    assert curve[35.0] == (0.4482, 1)
