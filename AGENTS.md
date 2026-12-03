# AGENTS.md — survival-statistics conventions for PRism

General project instructions (stack map, test commands, DRY rules, how to add a metric) are in [`CLAUDE.md`](CLAUDE.md). This file holds the conventions for Kaplan-Meier follow-up statistics — censoring marks, median follow-up, RMST and tests between cohorts. Each one exists because the obvious implementation gives a number that looks valid and is not.

Thresholds are settings, never literals: `KM_MIN_EVENTS` (default 10, read with `km_utils.min_events()`) and `KM_MAX_CENSOR_MARKS` (default 100, read with `km_utils.max_censor_marks()`).

---

## Censoring marks

- `km_result` returns `censor_times`: the distinct censoring times of the curve at 0.1-month precision. When a curve has more than `KM_MAX_CENSOR_MARKS` of them it returns `None` instead.
- Marks are all-or-nothing per chart. If any curve on a chart has `censor_times: None`, `KMGroupChart` draws no marks on any curve and says so under the chart. Never thin the marks or draw them on some curves only — both misstate where censoring happened.
- A mark is a "+" on the curve, so one that falls at the same time as an event stays visible on the vertical step. A patient censored at an event time was still at risk for that event, so the mark sits on the lower step.

## Median follow-up

- Median follow-up is the reverse Kaplan-Meier median (`km_utils.median_follow_up`): censoring is treated as the event.
- It is only valid on the overall-survival clock, where censoring means "last known alive". On PFS, EFS, TTNT or DOR the same arithmetic measures why the endpoint censored, not how long patients were followed.
- `km_result` therefore reports `median_follow_up` only when called with `follow_up=True`. Pass it for OS-clock curves only. The current callers are `os_km`, `landmark_os_km`, the OS lines in subgroup survival, POD24, pathway outcomes and post-transformation OS.
- It is `None` unless at least `min_events()` patients are censored. One or two censored patients would otherwise set the "median" on their own.
- It describes the cohort, not an endpoint. On a chart that shows OS next to PFS and EFS, show it once as a caption (see `SurvivalCurves.tsx`), not on the OS legend line.
- When the clock does not start at first-line start, say where it starts: pass `followUpFrom` to `KMGroupChart` ("from the landmark", "from transformation").

## RMST

- RMST is reported only as a difference between two groups: the `rmst` entry of `km_comparison`, shown as a column in `HazardRatioTable`. There is no per-curve RMST in `km_result` or in the chart legend.
- The horizon τ is the latest time at which both groups still have at least `min_events()` patients at risk — the smaller of the two `supported_horizon` values. Do not use the last observed time: one patient with long follow-up can move it by years and change the answer.
- `rmst_difference` returns `None` when either group has fewer than `min_events()` patients.
- The 95% CI is given only when both groups have a positive variance. A group with no event before τ contributes zero to the plug-in variance, and an interval built from the other group alone would understate the uncertainty.
- Any UI that shows an RMST difference prints τ beside it and states the at-risk rule. τ differs between rows of the same table.
- `rmst` uses the Greenwood plug-in variance, the form R's `survival` and `survRM2` use, with no small-sample correction. The tests in `test_km_utils.py` check it against a published R result, `scipy.stats.ecdf` and a bootstrap; keep them passing if you touch it.

## Tests between two groups

Log-rank, the Cox hazard ratio and the RMST difference all assume two independent groups, on one disease, defined at baseline. Subgroup splits of one cohort satisfy the first two by construction. Arbitrary cohorts do not, so `compare_cohorts` (`POST /api/metrics/compare/`) tests a pair only when all three hold, and otherwise returns `os` / `pfs` / `efs` as `None` with the reason:

1. **Disjoint.** No patient is in both cohorts, checked by primary key (`overlap == 0`).
2. **Same disease.** Both cohorts select the same disease after `cohorts.views.normalize_disease`, case-insensitively (`different_diseases` is false).
3. **Defined at baseline.** Neither cohort uses a filter in `_POST_BASELINE_PARAMS` (`backend/metrics/views.py`). The reasons come back separately as `reference_post_baseline` and `cohort_post_baseline` so the UI names the cohort that carries the filter.

Related rules:

- The post-baseline guard is applied where a comparison is built, not automatically. It covers cohort-vs-rest (`_survival_vs_rest`), saved-cohort compare (`compare_cohorts`) and the subgroup splits that pass `post_baseline=` to `_stratify`. A new from-baseline comparison must apply it itself.
- Subgroup splits defined after treatment starts (`by_sct`, `by_mrd`) return no hazard-ratio rows (`os_hr` / `pfs_hr` are empty) and a `not_comparable` reason, and `SubgroupSurvival` shows the immortal-time explanation instead of the table.
- Withheld is not the same as unavailable. The UI says "Not tested against …" with the reason when a pair is withheld, and "Survival tests unavailable" when the request failed.
- A test must describe the curves on screen. `useAnalytics` records the filters its metrics were fetched with (`metricsFilters`), and `testsForCurves` passes tests to the charts only when those equal the current filters.
- All cohorts in one request are built from a single org-scoped base queryset, so a filter payload cannot widen the population.

## Filter definitions in a request body

- Turn a dict of cohort filters into the request shape `apply_cohort_filters` reads with `cohorts.filters.request_from_filters`. It builds a real `QueryDict`, so scalars, numbers and booleans behave exactly as they do on `GET /metrics/`, and it raises `ValueError` on nested values — return that as a 400.
- Do not import `_FakeRequest` from `cohorts.saved_views` outside that module.
- The 10-values-per-filter cap (`FILTER_LIST_MAX_VALUES`) applies to saved cohorts. It does not apply to the live primary cohort, which `GET /metrics/` accepts uncapped.
