from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.utils import apply_org_scope
from cohorts.filters import apply_cohort_filters, request_from_filters
from cohorts.saved_views import FILTER_LIST_MAX_VALUES
from cohorts.views import normalize_disease
from patients.models import PatientInfo
from metrics.services import (
    response_rates,
    treatment_patterns,
    demographics,
    staging,
    labs,
    treatment_duration,
    survival,
    ttnt,
    switching,
    subgroup_survival,
    pathway_sunburst,
    dor,
    forest_plot,
    cohort_characterization,
    cohort_comparison,
    incidence,
    time_to_treatment,
    disease_state,
    therapy_categories,
    pod24,
    landmark_response,
    pathway_outcomes,
    transformation,
    eligibility,
)
from metrics.services.survival import landmark_os_km


MM_ONLY_DISEASES = {"multiple myeloma"}
FL_ONLY_DISEASES = {"follicular lymphoma"}


def _is_mm_request(request) -> bool:
    disease = (request.query_params.get("disease") or "").strip().lower()
    return disease in MM_ONLY_DISEASES


def _is_fl_request(request) -> bool:
    disease = (request.query_params.get("disease") or "").strip().lower()
    return disease in FL_ONLY_DISEASES


# Filters that define the population a cohort is drawn from. Everything else
# narrows the cohort within that population.
_SCOPE_PARAMS = ("disease", "org")


# Filters defined by something that happens after first-line start — the clock
# start of OS / PFS / EFS. A cohort selected on them either had to survive long
# enough to qualify (immortal-time bias) or is selected on the endpoint itself,
# so comparing it with everyone else from baseline measures the selection rule,
# not survival. The comparison is withheld and the UI says why.
_POST_BASELINE_PARAMS = {
    "therapy_lines_min":   "number of therapy lines",
    "therapy_lines_max":   "number of therapy lines",
    "second_line_therapy": "second-line therapy",
    "later_therapy":       "later-line therapy",
    "first_line_outcome":  "first-line outcome",
    "second_line_outcome": "second-line outcome",
    "later_outcome":       "later-line outcome",
    "refractory_status":   "refractory status",
    "has_sct":             "stem cell transplant",
    "mrd_status":          "MRD status",
}


def _post_baseline_filters(request):
    """Labels of the active filters that are defined after the survival clock starts."""
    labels = []
    for key, label in _POST_BASELINE_PARAMS.items():
        if any(request.query_params.getlist(key)) and label not in labels:
            labels.append(label)
    return labels


def _population_scope(request, base):
    """
    The population the cohort was filtered out of: the org-scoped base with
    only the disease / org selection applied. Used as the comparator universe
    for the cohort-vs-rest survival comparison.
    """
    scope = {key: request.query_params.getlist(key) for key in _SCOPE_PARAMS}
    return apply_cohort_filters(request_from_filters(scope), qs=base)


def _survival_vs_rest(request, base, qs, count):
    """
    Log-rank / hazard ratio of the cohort against the rest of its disease
    population. Returns None when there is nothing meaningful to compare with:
    no disease is selected (the remainder would pool unrelated diseases), or
    the cohort is the whole population.
    """
    disease = (request.query_params.get("disease") or "").strip()
    if not disease:
        return None
    scope = _population_scope(request, base)
    if scope.count() <= count:
        return None
    reference_label = f"Rest of {disease} population"
    post_baseline = _post_baseline_filters(request)
    if post_baseline:
        return {
            "reference_label": reference_label,
            "not_comparable": post_baseline,
            "os": None, "pfs": None, "efs": None,
        }
    rest = scope.exclude(pk__in=qs.values("pk"))
    return {
        "reference_label": reference_label,
        "not_comparable": [],
        **cohort_comparison.compute(qs, rest),
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def metrics(request):
    # Org-scope the unfiltered base once and share it between the cohort qs and
    # the eligibility funnel — scoping is several queries for non-staff users.
    base, err = apply_org_scope(PatientInfo.objects.all(), request.user)
    if err:
        return err

    qs = apply_cohort_filters(request, qs=base)
    count = qs.count()
    if count == 0:
        # Eligibility is still useful on an empty cohort — the funnel shows
        # where the population dropped off.
        return Response({"cohort": {"count": 0}, "eligibility": eligibility.compute(request, base)})

    payload = {
        "cohort":              {"count": count},
        "eligibility":         eligibility.compute(request, base),
        "response_rates":      response_rates.compute(qs),
        "treatment_patterns":  treatment_patterns.compute(qs),
        "demographics":        demographics.compute(qs),
        "staging":             staging.compute(qs),
        "labs":                labs.compute(qs),
        "treatment_duration":  treatment_duration.compute(qs),
        "survival":            survival.compute(qs),
        "ttnt":                ttnt.compute(qs),
        "switching":           switching.compute(qs),
        "pathway_sunburst":          pathway_sunburst.compute(qs),
        "dor":                       dor.compute(qs),
        "cohort_characterization":   cohort_characterization.compute(qs),
        "incidence":                 incidence.compute(qs),
        "time_to_treatment":         time_to_treatment.compute(qs),
        "landmark_survival":         landmark_os_km(qs),
        "disease_state":             disease_state.compute(qs),
        "therapy_categories":        therapy_categories.compute(qs),
        "pod24":                     pod24.compute(qs),
        "landmark_response":         landmark_response.compute(qs),
        "pathway_outcomes":          pathway_outcomes.compute(qs),
    }

    if _is_mm_request(request):
        payload["subgroup_survival"] = subgroup_survival.compute(qs)
        payload["forest_plot"] = forest_plot.compute(qs)

    if _is_fl_request(request):
        # Transformed patients are recorded with DLBCL as their current disease,
        # so the cohort qs above excludes them — rebuild with them re-included
        # or the transformation chart can never see them.
        t_qs = apply_cohort_filters(request, include_transformed=True, qs=base)
        payload["transformation"] = transformation.compute(t_qs)

    vs_rest = _survival_vs_rest(request, base, qs, count)
    if vs_rest:
        payload["survival_vs_rest"] = vs_rest

    return Response(payload)


# The dashboard overlays the primary cohort with at most this many saved cohorts.
MAX_COMPARE_COHORTS = 4


def _bad_request(detail):
    return Response({"detail": detail}, status=status.HTTP_400_BAD_REQUEST)


def _parse_compare_body(data):
    """
    Validate the compare payload and turn each filter set into the request
    shape the filter code reads. Returns (reference_request, cohorts, error)
    where cohorts is [(key, request)].
    """
    if not isinstance(data, dict):
        return None, None, "Request body must be a JSON object."
    reference, cohorts = data.get("reference"), data.get("cohorts")
    if not isinstance(reference, dict):
        return None, None, "reference must be a JSON object of cohort filters."
    if not isinstance(cohorts, list) or not 1 <= len(cohorts) <= MAX_COMPARE_COHORTS:
        return None, None, f"cohorts must be a list of 1 to {MAX_COMPARE_COHORTS} cohorts."
    for cohort in cohorts:
        if (not isinstance(cohort, dict) or not isinstance(cohort.get("key"), str)
                or not isinstance(cohort.get("filters"), dict)):
            return None, None, "Each cohort needs a string key and a filters object."
        # Saved cohorts were capped at this many values per filter when saved.
        # The reference is the live, possibly unsaved primary cohort, which
        # GET /metrics/ accepts uncapped — so it is not capped here either.
        for name, value in cohort["filters"].items():
            if isinstance(value, list) and len(value) > FILTER_LIST_MAX_VALUES:
                return None, None, (
                    f"Filter '{name}' has {len(value)} values; maximum is {FILTER_LIST_MAX_VALUES}."
                )
    try:
        reference_request = request_from_filters(reference)
        cohort_requests = [(c["key"], request_from_filters(c["filters"])) for c in cohorts]
    except ValueError as exc:
        return None, None, str(exc)
    return reference_request, cohort_requests, None


def _disease_key(filters_request):
    """Canonical, case-insensitive disease of a cohort; '' when none is selected."""
    disease = (filters_request.query_params.get("disease") or "").strip()
    return normalize_disease(disease).lower() if disease else ""


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def compare_cohorts(request):
    """
    Log-rank / hazard ratio / RMST difference for OS, PFS and EFS between the
    dashboard's primary cohort (the reference arm) and each saved cohort it is
    overlaid with in compare mode.

    Body: {"reference": {<cohort filters>},
           "cohorts": [{"key": "saved:12", "filters": {<cohort filters>}}, ...]}

    The cohorts arrive as filter definitions — the same ones the client used to
    fetch each curve — so the test always describes the curves on screen, and
    the primary cohort does not have to be saved. It is a POST only because the
    definitions do not fit a query string; nothing is written.

    Saved cohorts are arbitrary filter sets, so each pair is tested only when
    all of these hold; otherwise os / pfs / efs are None and the entry says why:
      - `overlap` == 0: no patient (by primary key) is in both cohorts. A
        two-sample test on overlapping groups is invalid — shared patients
        would count in both arms as if independent.
      - `different_diseases` is False: both cohorts select the same disease
        (after normalize_disease). As for cohort-vs-rest, survival is not
        compared across diseases; some such pairs are also split by an outcome
        (FL vs. DLBCL differ by transformation).
      - `reference_post_baseline` and `cohort_post_baseline` are empty: neither
        cohort is selected on something that happens after the survival clock
        starts (immortal-time bias; see _POST_BASELINE_PARAMS). The two lists
        are separate so the UI can name the cohort that carries the filter.

    Every cohort is built from one org-scoped base queryset, so a client cannot
    widen its population by naming an org in the payload.
    """
    reference_request, cohorts, error = _parse_compare_body(request.data)
    if error:
        return _bad_request(error)

    base, err = apply_org_scope(PatientInfo.objects.all(), request.user)
    if err:
        return err

    reference_qs = apply_cohort_filters(reference_request, qs=base)
    reference_post_baseline = _post_baseline_filters(reference_request)
    reference_disease = _disease_key(reference_request)

    results, testable = [], []
    for key, cohort_request in cohorts:
        qs = apply_cohort_filters(cohort_request, qs=base)
        entry = {
            "key": key,
            "overlap": qs.filter(pk__in=reference_qs.values("pk")).count(),
            "different_diseases": _disease_key(cohort_request) != reference_disease,
            "reference_post_baseline": reference_post_baseline,
            "cohort_post_baseline": _post_baseline_filters(cohort_request),
            "os": None, "pfs": None, "efs": None,
        }
        results.append(entry)
        if (entry["overlap"] == 0 and not entry["different_diseases"]
                and not entry["reference_post_baseline"] and not entry["cohort_post_baseline"]):
            testable.append((entry, qs))

    compared = cohort_comparison.compute_against(reference_qs, [qs for _, qs in testable])
    for (entry, _), stats in zip(testable, compared):
        entry.update(stats)

    return Response({"comparisons": results})
