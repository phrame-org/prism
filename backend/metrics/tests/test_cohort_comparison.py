"""Cohort vs. rest-of-population survival comparison (service + view wiring)."""
import datetime
from unittest.mock import MagicMock, patch

import pytest
from rest_framework.test import APIClient

from metrics.services import cohort_comparison

D = datetime.date
_START = D(2018, 1, 1)


class _FakeQS:
    def __init__(self, rows):
        self._rows = rows

    def filter(self, *args, **kwargs):
        return self

    def exclude(self, *args, **kwargs):
        return self

    def values(self, *fields):
        return [{f: r.get(f) for f in fields} for r in self._rows]


def _months_after(months):
    return _START + datetime.timedelta(days=int(months * 30.44))


def _patient(death_month=None, last_month=None):
    return {
        "first_line_start_date": _START,
        "first_line_end_date": None,
        "first_line_outcome": None,
        "second_line_start_date": None,
        "second_line_end_date": None,
        "second_line_outcome": None,
        "later_end_date": None,
        "later_outcome": None,
        "death_date": _months_after(death_month) if death_month else None,
        "last_treatment": _months_after(last_month) if last_month else None,
    }


def _dying(months):
    return [_patient(death_month=m) for m in months]


# Overlapping follow-up, cohort dying earlier. (Arms that never overlap have no
# finite hazard ratio — that case is tested separately.)
_EARLY = range(2, 26, 2)      # 12 deaths, months 2-24
_LATE = range(12, 72, 4)      # 15 deaths, months 12-68


def test_cohort_with_earlier_deaths_has_hr_above_one():
    cohort = _FakeQS(_dying(_EARLY))
    rest = _FakeQS(_dying(_LATE))
    result = cohort_comparison.compute(cohort, rest)

    os = result["os"]
    assert os["hr"] > 1
    assert os["ci_low"] > 1                           # CI excludes 1
    assert os["p_value"] < 0.001
    assert (os["n_comparison"], os["events_comparison"]) == (12, 12)
    assert (os["n_reference"], os["events_reference"]) == (15, 15)
    assert os["low_events"] is False


def test_all_three_endpoints_are_reported():
    result = cohort_comparison.compute(_FakeQS(_dying(_EARLY)), _FakeQS(_dying(_LATE)))
    assert set(result) == {"os", "pfs", "efs"}
    assert result["pfs"]["hr"] > 1                    # death is a PFS event too
    # EFS censors at 1L end; with no 1L end date and a death, the event counts
    assert result["efs"]["hr"] > 1


def test_thin_cohort_is_flagged_not_hidden():
    cohort = _FakeQS(_dying([4, 9, 15]))              # 3 events
    rest = _FakeQS(_dying(range(10, 50)))
    os = cohort_comparison.compute(cohort, rest)["os"]
    assert os is not None
    assert os["events_comparison"] == 3
    assert os["low_events"] is True


def test_no_events_anywhere_is_not_computable():
    alive = [_patient(last_month=m) for m in range(6, 30)]
    result = cohort_comparison.compute(_FakeQS(alive[:8]), _FakeQS(alive[8:]))
    assert result["os"] is None


def test_each_arm_is_fetched_once():
    """Three endpoints share one query per arm, not one per endpoint."""
    class _Counting(_FakeQS):
        calls = 0

        def values(self, *fields):
            type(self).calls += 1
            return super().values(*fields)

    cohort_comparison.compute(_Counting(_dying(_EARLY)), _Counting(_dying(_LATE)))
    assert _Counting.calls == 2


def test_tiny_early_event_cohort_against_a_large_population_does_not_blow_up():
    """Regression: a one-step (Peto) HR overflowed here and took down the endpoint."""
    rest = _FakeQS(_dying(range(12, 120)) * 10)        # 1080 patients
    for cohort_months in ([1], [1, 1, 2]):
        result = cohort_comparison.compute(_FakeQS(_dying(cohort_months)), rest)
        assert result["os"] is None                    # no finite estimate — say so


def test_empty_arm_is_not_computable():
    result = cohort_comparison.compute(_FakeQS([]), _FakeQS(_dying(range(2, 14))))
    assert result == {"os": None, "pfs": None, "efs": None}


# ---------------------------------------------------------------------------
# View wiring
# ---------------------------------------------------------------------------

_METRICS_URL = "/api/metrics/"
_PAYLOAD_SERVICES = [
    "response_rates", "treatment_patterns", "demographics", "staging", "labs",
    "treatment_duration", "survival", "ttnt", "switching", "pathway_sunburst",
    "dor", "cohort_characterization", "incidence", "time_to_treatment",
    "disease_state", "therapy_categories", "pod24", "landmark_response",
    "pathway_outcomes", "subgroup_survival", "forest_plot", "transformation",
    "eligibility", "cohort_comparison",
]


def _run_metrics(query, cohort_count, scope_count):
    """GET /api/metrics/ as staff with every payload service mocked out.
    The first apply_cohort_filters call builds the cohort; the last one builds
    the population scope it is compared against."""
    client = APIClient()
    user = MagicMock(is_staff=True, is_authenticated=True)
    client.force_authenticate(user=user)

    fake_base = MagicMock()
    cohort_qs = MagicMock()
    cohort_qs.count.return_value = cohort_count
    scope_qs = MagicMock()
    scope_qs.count.return_value = scope_count

    seen_params = []

    def fake_filters(request, **kwargs):
        # Every queryset — the comparator scope included — must be built from
        # the org-scoped base, never from the unscoped default.
        assert kwargs.get("qs") is fake_base
        seen_params.append(dict(request.query_params.lists()))
        return cohort_qs if len(seen_params) == 1 else scope_qs

    service_mocks = {
        name: MagicMock(compute=MagicMock(return_value={}))
        for name in _PAYLOAD_SERVICES
    }
    comparison = service_mocks["cohort_comparison"].compute
    comparison.return_value = {"os": {"hr": 1.5}, "pfs": None, "efs": None}

    with patch.multiple("metrics.views", **service_mocks,
                        landmark_os_km=MagicMock(return_value={})), \
         patch("metrics.views.apply_org_scope", return_value=(fake_base, None)), \
         patch("metrics.views.apply_cohort_filters", side_effect=fake_filters):
        resp = client.get(f"{_METRICS_URL}?{query}")
    return resp, comparison, seen_params, cohort_qs, scope_qs


def test_view_compares_filtered_cohort_against_rest_of_disease_population():
    resp, comparison, seen, cohort_qs, scope_qs = _run_metrics(
        "disease=Mantle+Cell+Lymphoma&stage=I&gender=male&ecog=0",
        cohort_count=12, scope_count=400,
    )

    assert resp.status_code == 200
    vs_rest = resp.data["survival_vs_rest"]
    assert vs_rest["reference_label"] == "Rest of Mantle Cell Lymphoma population"
    assert vs_rest["not_comparable"] == []
    assert vs_rest["os"] == {"hr": 1.5}

    # The scope keeps only the population-defining filters — the narrowing
    # filters (stage, gender, ECOG) must not leak into the comparator.
    assert seen[-1] == {"disease": ["Mantle Cell Lymphoma"]}

    # Reference arm = scope minus the cohort
    scope_qs.exclude.assert_called_once()
    assert "pk__in" in scope_qs.exclude.call_args.kwargs
    comparison.assert_called_once_with(cohort_qs, scope_qs.exclude.return_value)


def test_view_withholds_comparison_for_cohorts_defined_after_treatment_start():
    """A cohort selected on a post-baseline event (got a 2nd line, had SCT, a
    response outcome) survived long enough to qualify — comparing it with
    everyone else from first-line start would show a spurious benefit."""
    resp, comparison, *_ = _run_metrics(
        "disease=Multiple+Myeloma&has_sct=true&second_line_therapy=DRd&stage=I",
        cohort_count=40, scope_count=400,
    )
    vs_rest = resp.data["survival_vs_rest"]
    assert vs_rest["not_comparable"] == ["second-line therapy", "stem cell transplant"]
    assert vs_rest["os"] is None and vs_rest["pfs"] is None and vs_rest["efs"] is None
    assert vs_rest["reference_label"] == "Rest of Multiple Myeloma population"
    comparison.assert_not_called()


def test_view_reports_one_label_for_paired_post_baseline_filters():
    resp, *_ = _run_metrics(
        "disease=Multiple+Myeloma&therapy_lines_min=2&therapy_lines_max=4",
        cohort_count=40, scope_count=400,
    )
    assert resp.data["survival_vs_rest"]["not_comparable"] == ["number of therapy lines"]


def test_view_compares_cohorts_defined_at_baseline():
    resp, comparison, *_ = _run_metrics(
        "disease=Multiple+Myeloma&stage=I&gender=male&ecog=0&first_line_therapy=VRd&age_min=60",
        cohort_count=40, scope_count=400,
    )
    assert resp.data["survival_vs_rest"]["not_comparable"] == []
    comparison.assert_called_once()


def test_population_scope_runs_through_the_real_filter_code():
    """Unmocked: the request shim must work with apply_cohort_filters, keep the
    disease filter, drop the narrowing ones, and the rest arm must exclude the
    cohort by primary key."""
    from types import SimpleNamespace
    from django.http import QueryDict
    from cohorts.filters import apply_cohort_filters
    from metrics.views import _population_scope
    from patients.models import PatientInfo

    request = SimpleNamespace(
        query_params=QueryDict("disease=Mantle+Cell+Lymphoma&gender=male&ecog=0&age_min=60")
    )
    base = PatientInfo.objects.all()
    cohort = apply_cohort_filters(request, qs=base)
    scope = _population_scope(request, base)
    rest = scope.exclude(pk__in=cohort.values("pk"))

    def where(queryset):
        # Only the WHERE clause — the SELECT list names every column
        return str(queryset.query).lower().split(" where ", 1)[1]

    scope_where, cohort_where, rest_where = where(scope), where(cohort), where(rest)
    assert "mantle cell lymphoma" in scope_where
    for narrowing in ("gender", "ecog_performance_status", "patient_age"):
        assert narrowing in cohort_where
        assert narrowing not in scope_where
    # rest = scope AND NOT (pk IN (cohort subquery carrying the narrowing filters))
    assert "not (" in rest_where and " in (select" in rest_where
    assert "gender" in rest_where


def test_view_keeps_org_selection_in_the_comparator_scope():
    _, _, seen, _, _ = _run_metrics(
        "disease=Follicular+Lymphoma&org=Some+Org&stage=I",
        cohort_count=12, scope_count=400,
    )
    assert seen[-1] == {"disease": ["Follicular Lymphoma"], "org": ["Some Org"]}


def test_view_omits_comparison_when_cohort_is_the_whole_population():
    resp, comparison, *_ = _run_metrics(
        "disease=Follicular+Lymphoma", cohort_count=400, scope_count=400,
    )
    assert resp.status_code == 200
    assert "survival_vs_rest" not in resp.data
    comparison.assert_not_called()


def test_view_omits_comparison_without_a_disease_filter():
    """Without a disease the remainder pools unrelated diseases — not a comparator."""
    resp, comparison, seen, *_ = _run_metrics("stage=I", cohort_count=12, scope_count=400)
    assert resp.status_code == 200
    assert "survival_vs_rest" not in resp.data
    comparison.assert_not_called()
    assert len(seen) == 1          # no comparator scope was even built
