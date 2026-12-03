import pytest
from metrics.services.km_utils import (
    at_risk_monthly,
    km_comparison,
    km_curve,
    km_median_ci,
    km_result,
    log_rank_hr,
    log_rank_p,
    pairwise_hr,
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
