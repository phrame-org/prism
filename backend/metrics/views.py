from types import SimpleNamespace

from django.http import QueryDict
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.utils import apply_org_scope
from cohorts.filters import apply_cohort_filters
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
    params = QueryDict(mutable=True)
    for key in _SCOPE_PARAMS:
        values = request.query_params.getlist(key)
        if values:
            params.setlist(key, values)
    return apply_cohort_filters(SimpleNamespace(query_params=params), qs=base)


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
