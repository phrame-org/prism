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


# ---------------------------------------------------------------------------
# Saved-cohort comparison (compare mode): service
# ---------------------------------------------------------------------------

_REFERENCE = range(12, 132, 4)     # 30 deaths, months 12-128
_COHORT = range(2, 42, 2)          # 20 deaths, months 2-40


def test_compute_against_compares_each_cohort_with_the_shared_reference():
    reference = _FakeQS(_dying(_REFERENCE))
    early, same = _FakeQS(_dying(_COHORT)), _FakeQS(_dying(range(14, 134, 4)))
    first, second = cohort_comparison.compute_against(reference, [early, same])

    assert first == cohort_comparison.compute(early, reference)
    assert first["os"]["hr"] > 1 and first["os"]["p_value"] < 0.001
    assert second["os"]["ci_low"] < 1 < second["os"]["ci_high"]
    # RMST difference rides along: the early-death cohort loses time. The
    # horizon is where both arms still have 10 patients at risk (month 22 for
    # the cohort, 92 for the reference).
    rmst = first["os"]["rmst"]
    assert rmst["tau"] == 22.0
    assert rmst["difference"] < 0 and rmst["ci_high"] < 0


def test_compute_against_fetches_the_reference_once():
    class _Counting(_FakeQS):
        calls = 0

        def values(self, *fields):
            type(self).calls += 1
            return super().values(*fields)

    reference = _Counting(_dying(_LATE))
    cohort_comparison.compute_against(reference, [_FakeQS(_dying(_EARLY))] * 3)
    assert _Counting.calls == 1


def test_compute_against_nothing_does_not_touch_the_reference():
    class _Exploding(_FakeQS):
        def values(self, *fields):
            raise AssertionError("reference must not be fetched when no pair is testable")

    assert cohort_comparison.compute_against(_Exploding([]), []) == []


# ---------------------------------------------------------------------------
# Saved-cohort comparison (compare mode): view
# ---------------------------------------------------------------------------

_COMPARE_URL = "/api/metrics/compare/"
_MM = "Multiple Myeloma"


def _run_compare(body, overlaps=None, real_filters=False):
    """POST /api/metrics/compare/ with the filter layer mocked.
    overlaps: shared-patient count per cohort `_label` (default 0 = disjoint).
    real_filters: also run every filter set through the real
    apply_cohort_filters and compile its SQL, so a value the filter code
    cannot digest fails the test the way it would fail the request.
    Returns (response, compute_against mock, query params seen, querysets by label)."""
    from cohorts.filters import apply_cohort_filters as real_apply
    from patients.models import PatientInfo

    client = APIClient()
    client.force_authenticate(user=MagicMock(is_staff=True, is_authenticated=True))

    fake_base = MagicMock(name="base")
    seen, querysets = [], {}

    def fake_filters(request, **kwargs):
        # Every cohort — reference and comparison — is built from the one
        # org-scoped base, never from the unscoped default.
        assert kwargs.get("qs") is fake_base
        if real_filters:
            str(real_apply(request, qs=PatientInfo.objects.all()).query)
        params = dict(request.query_params.lists())
        seen.append(params)
        label = request.query_params.get("_label", f"qs{len(seen)}")
        qs = MagicMock(name=label)
        qs.filter.return_value.count.return_value = (overlaps or {}).get(label, 0)
        querysets[label] = qs
        return qs

    compute_against = MagicMock(
        side_effect=lambda ref, qss: [{"os": {"hr": 1.5}, "pfs": None, "efs": None} for _ in qss]
    )
    with patch("metrics.views.apply_org_scope", return_value=(fake_base, None)), \
         patch("metrics.views.apply_cohort_filters", side_effect=fake_filters), \
         patch("metrics.views.cohort_comparison.compute_against", compute_against):
        resp = client.post(_COMPARE_URL, body, format="json")
    return resp, compute_against, seen, querysets


def _body(*cohorts, reference=None):
    return {
        "reference": reference or {"_label": "ref", "disease": _MM, "stage": ["ISS Stage I"]},
        "cohorts": [{"key": c["_label"], "filters": c} for c in cohorts],
    }


def _entry(key, **over):
    return {
        "key": key, "overlap": 0, "different_diseases": False,
        "reference_post_baseline": [], "cohort_post_baseline": [],
        "os": None, "pfs": None, "efs": None, **over,
    }


def test_compare_view_tests_disjoint_cohorts_against_the_primary():
    resp, compute_against, _, qs = _run_compare(_body(
        {"_label": "saved:1", "disease": _MM, "stage": ["ISS Stage III"]},
    ))
    assert resp.status_code == 200
    assert resp.data == {"comparisons": [_entry("saved:1", os={"hr": 1.5})]}
    # Overlap is detected by primary key against the reference cohort
    qs["saved:1"].filter.assert_called_once_with(pk__in=qs["ref"].values.return_value)
    qs["ref"].values.assert_called_with("pk")
    # The saved cohort is the comparison arm, the primary cohort the reference
    compute_against.assert_called_once_with(qs["ref"], [qs["saved:1"]])


def test_compare_view_withholds_the_test_when_cohorts_share_patients():
    """Stage I vs. males: the same patient can be in both — not two samples."""
    resp, compute_against, _, qs = _run_compare(
        _body({"_label": "saved:1", "disease": _MM, "gender": "male"}),
        overlaps={"saved:1": 37},
    )
    assert resp.data["comparisons"] == [_entry("saved:1", overlap=37)]
    compute_against.assert_called_once_with(qs["ref"], [])


def test_compare_view_withholds_the_test_for_a_post_baseline_saved_cohort():
    """Immortal-time guard, as for cohort-vs-rest: a cohort defined by getting
    a transplant survived long enough to get one."""
    resp, compute_against, *_ = _run_compare(_body(
        {"_label": "saved:1", "disease": _MM, "stage": ["ISS Stage III"],
         "has_sct": True, "second_line_therapy": ["DRd"]},
    ))
    assert resp.data["comparisons"] == [_entry(
        "saved:1", cohort_post_baseline=["second-line therapy", "stem cell transplant"],
    )]
    assert compute_against.call_args.args[1] == []


def test_compare_view_attributes_a_post_baseline_filter_to_the_cohort_that_has_it():
    """Regression: primary 'No SCT' against saved 'Stage III' reported the
    transplant filter as a property of Stage III."""
    resp, compute_against, *_ = _run_compare(_body(
        {"_label": "saved:1", "disease": _MM, "stage": ["ISS Stage III"]},
        {"_label": "saved:2", "disease": _MM, "stage": ["ISS Stage II"], "mrd_status": "Negative"},
        reference={"_label": "ref", "disease": _MM, "has_sct": False},
    ))
    first, second = resp.data["comparisons"]
    assert first == _entry("saved:1", reference_post_baseline=["stem cell transplant"])
    assert second == _entry(
        "saved:2", reference_post_baseline=["stem cell transplant"], cohort_post_baseline=["MRD status"],
    )
    assert compute_against.call_args.args[1] == []


@pytest.mark.parametrize("reference_disease, cohort_disease, different", [
    ("Multiple Myeloma", "Follicular Lymphoma", True),
    ("Follicular Lymphoma", "Diffuse Large B-Cell Lymphoma", True),   # split by transformation
    ("Follicular Lymphoma", "Follicular lymphoma", False),            # case variant, same disease
    ("Follicular Lymphoma", " follicular lymphoma ", False),
    ("Breast Cancer", "ER|ERBB2 Breast cancer", False),               # FHIR coding artifact
    ("Multiple Myeloma", None, True),                                 # one cohort pools every disease
    (None, None, False),
])
def test_compare_view_withholds_the_test_across_diseases(reference_disease, cohort_disease, different):
    """As for cohort-vs-rest, survival is not compared across diseases."""
    reference = {"_label": "ref", "stage": ["I"]}
    cohort = {"_label": "saved:1", "stage": ["III"]}
    if reference_disease:
        reference["disease"] = reference_disease
    if cohort_disease:
        cohort["disease"] = cohort_disease
    resp, compute_against, *_ = _run_compare(_body(cohort, reference=reference))

    entry = resp.data["comparisons"][0]
    assert entry["different_diseases"] is different
    assert (entry["os"] is None) is different
    assert len(compute_against.call_args.args[1]) == (0 if different else 1)


def test_compare_view_decides_each_pair_independently():
    resp, compute_against, _, qs = _run_compare(
        _body(
            {"_label": "saved:1", "disease": _MM, "stage": ["ISS Stage II"]},
            {"_label": "saved:2", "disease": _MM, "age_min": 70},
            {"_label": "saved:3", "disease": _MM, "stage": ["ISS Stage III"]},
            {"_label": "saved:4", "disease": "Follicular Lymphoma"},
        ),
        overlaps={"saved:2": 5},
    )
    by_key = {c["key"]: c for c in resp.data["comparisons"]}
    assert list(by_key) == ["saved:1", "saved:2", "saved:3", "saved:4"]
    assert by_key["saved:1"]["os"] == {"hr": 1.5}
    assert by_key["saved:2"]["os"] is None and by_key["saved:2"]["overlap"] == 5
    assert by_key["saved:3"]["os"] == {"hr": 1.5}
    assert by_key["saved:4"]["os"] is None and by_key["saved:4"]["different_diseases"] is True
    compute_against.assert_called_once_with(qs["ref"], [qs["saved:1"], qs["saved:3"]])


def test_compare_view_identical_cohorts_overlap_completely():
    same = {"disease": _MM, "stage": ["ISS Stage I"]}
    resp, *_ = _run_compare(_body({"_label": "saved:1", **same}), overlaps={"saved:1": 120})
    assert resp.data["comparisons"][0]["overlap"] == 120
    assert resp.data["comparisons"][0]["os"] is None


@pytest.mark.parametrize("body", [
    {},
    {"reference": {}, "cohorts": []},
    {"reference": "disease=MM", "cohorts": [{"key": "a", "filters": {}}]},
    {"reference": {}, "cohorts": [{"key": "a"}]},
    {"reference": {}, "cohorts": [{"key": 3, "filters": {}}]},
    {"reference": {}, "cohorts": [{"key": str(i), "filters": {}} for i in range(5)]},
    # A saved cohort cannot hold more than 10 values per filter
    {"reference": {}, "cohorts": [{"key": "a", "filters": {"stage": [str(i) for i in range(11)]}}]},
    # Nested values cannot be filter values
    {"reference": {"stage": [["I", "II"]]}, "cohorts": [{"key": "a", "filters": {}}]},
    {"reference": {"age_min": {"gte": 60}}, "cohorts": [{"key": "a", "filters": {}}]},
    {"reference": {}, "cohorts": [{"key": "a", "filters": {"gender": [{"x": 1}]}}]},
])
def test_compare_view_rejects_malformed_bodies(body):
    resp, compute_against, seen, _ = _run_compare(body)
    assert resp.status_code == 400
    assert "detail" in resp.data
    assert seen == []
    compute_against.assert_not_called()


def test_compare_view_does_not_cap_the_live_primary_cohort():
    """Regression: the save-time cap of 10 values per filter was applied to the
    reference too, so an 11-regimen primary cohort got a 400 and no table —
    although GET /metrics/ draws that cohort's curves without complaint."""
    regimens = [f"Regimen {i}" for i in range(11)]
    resp, compute_against, seen, _ = _run_compare(_body(
        {"_label": "saved:1", "disease": _MM, "stage": ["ISS Stage III"]},
        reference={"_label": "ref", "disease": _MM, "first_line_therapy": regimens},
    ))
    assert resp.status_code == 200
    assert seen[0]["first_line_therapy"] == regimens
    assert resp.data["comparisons"][0]["os"] == {"hr": 1.5}


@pytest.mark.parametrize("filters, expected_params", [
    # Regression: each of these raised IndexError / AttributeError -> HTTP 500
    ({"age_min": []}, {}),
    ({"gender": [1]}, {"gender": ["1"]}),
    ({"tp53_disruption": [True]}, {"tp53_disruption": ["true"]}),
    # ... and the shapes the client actually sends
    ({"has_sct": False, "age_min": 65, "age_max": 80.0, "gender": "male"},
     {"has_sct": ["false"], "age_min": ["65"], "age_max": ["80"], "gender": ["male"]}),
    ({"stage": ["ISS Stage I", "ISS Stage II"], "race": [], "mrd_status": None, "gender": ""},
     {"stage": ["ISS Stage I", "ISS Stage II"]}),
    ({"hemoglobin_min": 9.5, "tp53_disruption": True, "high_risk_cytogenetics": False},
     {"hemoglobin_min": ["9.5"], "tp53_disruption": ["true"], "high_risk_cytogenetics": ["false"]}),
])
def test_compare_view_body_values_run_through_the_real_filter_code(filters, expected_params):
    for as_reference in (True, False):
        reference = {"_label": "ref", "disease": _MM, **(filters if as_reference else {})}
        cohort = {"_label": "saved:1", "disease": _MM, **({} if as_reference else filters)}
        resp, _, seen, _ = _run_compare(_body(cohort, reference=reference), real_filters=True)
        assert resp.status_code == 200
        params = dict(seen[0 if as_reference else 1])
        assert params.pop("_label") and params.pop("disease") == [_MM]
        assert params == expected_params


def test_compare_view_requires_authentication():
    resp = APIClient().post(_COMPARE_URL, _body({"_label": "saved:1"}), format="json")
    assert resp.status_code in (401, 403)


def test_compare_view_returns_the_org_scope_error():
    from rest_framework.response import Response
    client = APIClient()
    client.force_authenticate(user=MagicMock(is_staff=False, is_authenticated=True))
    denied = Response({"detail": "No visible organizations."}, status=403)
    with patch("metrics.views.apply_org_scope", return_value=(None, denied)), \
         patch("metrics.views.apply_cohort_filters") as filters:
        resp = client.post(_COMPARE_URL, _body({"_label": "saved:1"}), format="json")
    assert resp.status_code == 403
    filters.assert_not_called()


def test_compare_overlap_query_runs_through_the_real_filter_code():
    """Unmocked: filter dicts must work with apply_cohort_filters, and the
    overlap check must be 'cohort AND pk IN (reference)'."""
    from cohorts.filters import apply_cohort_filters, request_from_filters
    from metrics.views import _disease_key, _post_baseline_filters
    from patients.models import PatientInfo

    base = PatientInfo.objects.filter(organization__name__in=["Visible Org"])
    reference_request = request_from_filters({"disease": "Mantle Cell Lymphoma", "gender": "male"})
    cohort_request = request_from_filters({"disease": "Mantle Cell Lymphoma", "age_min": 60, "has_sct": True})
    reference = apply_cohort_filters(reference_request, qs=base)
    cohort = apply_cohort_filters(cohort_request, qs=base)
    overlap = cohort.filter(pk__in=reference.values("pk"))

    where = str(overlap.query).lower().split(" where ", 1)[1]
    assert "patient_age" in where                       # the cohort's own filter
    assert " in (select" in where and "gender" in where  # ... AND pk IN (reference)
    assert where.count("visible org") == 2              # both arms are org-scoped

    assert _post_baseline_filters(reference_request) == []
    assert _post_baseline_filters(cohort_request) == ["stem cell transplant"]
    # JSON booleans and blanks behave like their query-string forms
    assert _post_baseline_filters(request_from_filters({"has_sct": False})) == ["stem cell transplant"]
    assert _post_baseline_filters(request_from_filters({"refractory_status": "", "mrd_status": None})) == []
    assert _disease_key(reference_request) == _disease_key(cohort_request) == "mantle cell lymphoma"
    assert _disease_key(request_from_filters({})) == ""
