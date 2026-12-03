"""
Cohort vs. the rest of the population: log-rank p-value and hazard ratio with
95% CI for OS / PFS / EFS, comparing the filtered cohort against the patients
its filters excluded.

Gives a narrow cohort's curve a comparator, so a reader can see whether the
apparent difference from the wider population is distinguishable from noise.
The comparison is unadjusted and exploratory — slicing a population by
filters invites multiplicity, and the UI must say so.

The view builds both querysets (cohort, and the same disease/org scope minus
the cohort) so cohort filters and org scoping compose in one place.
"""
from metrics.services.km_utils import km_comparison
from metrics.services.survival import (
    _efs_times_events,
    _os_times_events,
    _pfs_times_events,
)

_ENDPOINTS = (
    ("os",  _os_times_events),
    ("pfs", _pfs_times_events),
    ("efs", _efs_times_events),
)

# Union of the fields the three endpoint extractors read.
_FIELDS = (
    "first_line_start_date", "first_line_end_date", "first_line_outcome",
    "second_line_start_date", "second_line_end_date", "second_line_outcome",
    "later_end_date", "later_outcome",
    "death_date", "last_treatment",
)


class _Rows:
    """
    One fetch of an arm's rows, served to each endpoint extractor through the
    `.values()` interface they expect — one query per arm instead of three.
    """

    def __init__(self, qs):
        self._rows = list(qs.values(*_FIELDS))

    def values(self, *_fields):
        return self._rows


def _compare(comparison_rows, reference_rows):
    return {
        key: km_comparison(times_events(comparison_rows), times_events(reference_rows))
        for key, times_events in _ENDPOINTS
    }


def compute(qs, rest_qs):
    """
    qs: the cohort (comparison arm). rest_qs: everyone else in scope (reference).
    Returns {os, pfs, efs}; each is a km_comparison dict, or None when the
    comparison is not computable (an empty arm or no events).
    """
    return _compare(_Rows(qs), _Rows(rest_qs))


def compute_against(reference_qs, cohort_qss):
    """
    Each cohort in cohort_qss (comparison arm) against one shared reference
    cohort, fetching the reference rows once. The caller must have established
    that every cohort is disjoint from the reference — the log-rank test and
    the Cox model both assume two separate groups of patients.
    Returns one {os, pfs, efs} dict per cohort, in order.
    """
    if not cohort_qss:
        return []
    reference = _Rows(reference_qs)
    return [_compare(_Rows(qs), reference) for qs in cohort_qss]
