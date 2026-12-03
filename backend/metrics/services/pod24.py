"""
POD24 split: separate patients who progressed within 24 months of first-line
treatment start from those who did not, and compare overall survival.

Clock start is explicitly the first-line treatment start date
(`first_line_start_date`) — this is surfaced in the payload as `clock_start`
so the UI can state it, per the proposal's limitation note.

Progression event date = earliest of:
  - any line end date where that line's outcome was "Progressive Disease"
  - second-line start date (treatment change acts as a progression surrogate,
    consistent with the EFS definition in survival.py)
  - death date

Groups:
  - pod24        — event within 24 months of 1L start
  - no_pod24     — event after 24 months, or no event with >= 24 months follow-up
  - unevaluable  — no 1L start date, or censored before 24 months with no event
"""
from metrics.services.km_utils import km_curve, km_result, log_rank_p, min_events, pairwise_hr

POD24_MONTHS = 24.0
_DAYS_PER_MONTH = 30.44

_FIELDS = (
    "first_line_start_date",
    "first_line_end_date", "first_line_outcome",
    "second_line_end_date", "second_line_outcome",
    "later_end_date", "later_outcome",
    "second_line_start_date",
    "death_date", "last_treatment",
)


def _event_date(row):
    candidates = []
    for end_f, out_f in (
        ("first_line_end_date", "first_line_outcome"),
        ("second_line_end_date", "second_line_outcome"),
        ("later_end_date", "later_outcome"),
    ):
        if row[end_f] and (row[out_f] or "") == "Progressive Disease":
            candidates.append(row[end_f])
    if row["second_line_start_date"]:
        candidates.append(row["second_line_start_date"])
    if row["death_date"]:
        candidates.append(row["death_date"])
    return min(candidates) if candidates else None


def _classify(row):
    """Return 'pod24' | 'no_pod24' | 'unevaluable' for one patient row."""
    start = row["first_line_start_date"]
    if not start:
        return "unevaluable"

    event = _event_date(row)
    if event:
        months = (event - start).days / _DAYS_PER_MONTH
        return "pod24" if months <= POD24_MONTHS else "no_pod24"

    follow_up_end = row["last_treatment"] or row["death_date"]
    if follow_up_end:
        months = (follow_up_end - start).days / _DAYS_PER_MONTH
        if months >= POD24_MONTHS:
            return "no_pod24"
    return "unevaluable"


def _os_times_events(row):
    """OS from 1L start to death; censored at last_treatment. Mirrors survival._os_times_events."""
    start = row["first_line_start_date"]
    if not start:
        return None
    if row["death_date"]:
        end, event = row["death_date"], True
    elif row["last_treatment"]:
        end, event = row["last_treatment"], False
    else:
        return None
    duration = (end - start).days / _DAYS_PER_MONTH
    if duration <= 0:
        return None
    return (duration, event)


def _progression_time_event(row):
    """
    Time to the POD24-defining event from 1L start; censored at last follow-up.
    Returns (duration_months, event) or None when the patient has no follow-up.
    """
    start = row["first_line_start_date"]
    if not start:
        return None
    event = _event_date(row)
    end = event or row["last_treatment"]
    if not end:
        return None
    duration = (end - start).days / _DAYS_PER_MONTH
    if duration <= 0:
        return None
    return (duration, event is not None)


def _pod24_rate(times_events):
    """
    POD24 rate as the Kaplan-Meier estimate of progression by 24 months
    (1 - S(24)) with its 95% CI. Unlike a count over "evaluable" patients,
    this keeps event-free patients with short follow-up in the risk set until
    they are censored — dropping them while keeping every early progressor
    would bias the rate upward.
    """
    n = len(times_events)
    events = sum(1 for t, ev in times_events if ev and round(t, 1) <= POD24_MONTHS)
    at_24 = None
    for pt in km_curve(times_events):
        if pt["time"] > POD24_MONTHS:
            break
        at_24 = pt
    # With no event yet the KM band is degenerate (0-0) — report no interval
    # rather than false certainty.
    has_ci = at_24 is not None and at_24["survival"] < 1
    return {
        "count":   events,
        "n":       n,
        "pct":     round((1 - at_24["survival"]) * 100, 1) if at_24 else 0,
        "ci_low":  round((1 - at_24["ci_upper"]) * 100, 1) if has_ci else None,
        "ci_high": round((1 - at_24["ci_lower"]) * 100, 1) if has_ci else None,
        "low_n":   n > 0 and events < min_events(),
    }


def compute(qs):
    rows = qs.values(*_FIELDS)

    counts = {"pod24": 0, "no_pod24": 0, "unevaluable": 0}
    km_te = {"pod24": [], "no_pod24": []}
    progression_te = []
    for row in rows:
        progression = _progression_time_event(row)
        if progression:
            progression_te.append(progression)
        key = _classify(row)
        counts[key] += 1
        if key != "unevaluable":
            te = _os_times_events(row)
            if te:
                km_te[key].append(te)

    total = sum(counts.values())

    # OS comparison is a 24-month landmark analysis: death is a POD24-defining
    # event, so the no-POD24 arm structurally cannot have deaths before month
    # 24 and a naive log-rank test from time 0 would measure the classification
    # rule rather than survival. Instead, compare only patients alive and in
    # follow-up at 24 months, with times shifted to the landmark.
    shifted = {
        key: [
            (round(t - POD24_MONTHS, 1), event)
            for t, event in te
            if t > POD24_MONTHS
        ]
        for key, te in km_te.items()
    }

    return {
        "clock_start": "first_line_start_date",
        "window_months": POD24_MONTHS,
        "landmark_months": POD24_MONTHS,
        "groups": [
            {
                "key": "pod24",
                "label": "POD24",
                "count": counts["pod24"],
                "pct": round(counts["pod24"] / total * 100, 1) if total else 0,
            },
            {
                "key": "no_pod24",
                "label": "No POD24",
                "count": counts["no_pod24"],
                "pct": round(counts["no_pod24"] / total * 100, 1) if total else 0,
            },
            {
                "key": "unevaluable",
                "label": "Unevaluable (< 24 months follow-up)",
                "count": counts["unevaluable"],
                "pct": round(counts["unevaluable"] / total * 100, 1) if total else 0,
            },
        ],
        "os": [
            {"label": "POD24", **km_result(shifted["pod24"], follow_up=True)},
            {"label": "No POD24", **km_result(shifted["no_pod24"], follow_up=True)},
        ],
        "os_p": log_rank_p([shifted["pod24"], shifted["no_pod24"]]),
        "os_hr": pairwise_hr(
            [("POD24", shifted["pod24"]), ("No POD24", shifted["no_pod24"])],
            reference="No POD24",
        ),
        # Kaplan-Meier estimate of progression by 24 months, with 95% CI.
        # `count` = POD24 events, `n` = patients with follow-up, `low_n` = too few events.
        "pod24_rate": _pod24_rate(progression_te),
    }
