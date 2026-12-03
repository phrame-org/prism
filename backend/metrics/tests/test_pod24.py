import datetime
import pytest
from metrics.services.pod24 import compute, _classify, POD24_MONTHS

D = datetime.date


class _FakeQS:
    def __init__(self, rows):
        self._rows = rows

    def values(self, *_fields):
        return self._rows


def _row(**overrides):
    row = {
        "first_line_start_date": None,
        "first_line_end_date": None,
        "first_line_outcome": None,
        "second_line_end_date": None,
        "second_line_outcome": None,
        "later_end_date": None,
        "later_outcome": None,
        "second_line_start_date": None,
        "death_date": None,
        "last_treatment": None,
    }
    row.update(overrides)
    return row


def _months_after(start, months):
    return start + datetime.timedelta(days=int(months * 30.44))


# ---------------------------------------------------------------------------
# _classify — group boundaries
# ---------------------------------------------------------------------------

def test_pd_within_24_months_is_pod24():
    start = D(2023, 1, 1)
    row = _row(
        first_line_start_date=start,
        first_line_end_date=_months_after(start, 12),
        first_line_outcome="Progressive Disease",
    )
    assert _classify(row) == "pod24"


def test_pd_exactly_at_24_months_is_pod24():
    start = D(2023, 1, 1)
    row = _row(
        first_line_start_date=start,
        first_line_end_date=_months_after(start, POD24_MONTHS),
        first_line_outcome="Progressive Disease",
    )
    assert _classify(row) == "pod24"


def test_pd_after_24_months_is_no_pod24():
    start = D(2023, 1, 1)
    row = _row(
        first_line_start_date=start,
        first_line_end_date=_months_after(start, 30),
        first_line_outcome="Progressive Disease",
    )
    assert _classify(row) == "no_pod24"


def test_second_line_start_counts_as_progression():
    start = D(2023, 1, 1)
    row = _row(
        first_line_start_date=start,
        second_line_start_date=_months_after(start, 18),
    )
    assert _classify(row) == "pod24"


def test_death_within_window_is_pod24():
    start = D(2023, 1, 1)
    row = _row(first_line_start_date=start, death_date=_months_after(start, 10))
    assert _classify(row) == "pod24"


def test_no_event_with_sufficient_follow_up_is_no_pod24():
    start = D(2023, 1, 1)
    row = _row(
        first_line_start_date=start,
        first_line_outcome="Complete Response",
        last_treatment=_months_after(start, 36),
    )
    assert _classify(row) == "no_pod24"


def test_censored_before_24_months_is_unevaluable():
    start = D(2023, 1, 1)
    row = _row(
        first_line_start_date=start,
        first_line_outcome="Complete Response",
        last_treatment=_months_after(start, 12),
    )
    assert _classify(row) == "unevaluable"


def test_missing_first_line_start_is_unevaluable():
    assert _classify(_row(death_date=D(2024, 1, 1))) == "unevaluable"


# ---------------------------------------------------------------------------
# compute — structure, counts, KM output
# ---------------------------------------------------------------------------

def test_compute_structure_and_counts():
    start = D(2022, 1, 1)
    rows = [
        # 2 POD24
        _row(first_line_start_date=start,
             first_line_end_date=_months_after(start, 12),
             first_line_outcome="Progressive Disease",
             death_date=_months_after(start, 30)),
        _row(first_line_start_date=start,
             second_line_start_date=_months_after(start, 20),
             death_date=_months_after(start, 40)),
        # 1 no POD24
        _row(first_line_start_date=start,
             first_line_outcome="Complete Response",
             last_treatment=_months_after(start, 48)),
        # 1 unevaluable
        _row(first_line_start_date=start,
             last_treatment=_months_after(start, 6)),
    ]
    result = compute(_FakeQS(rows))

    assert result["clock_start"] == "first_line_start_date"
    assert result["window_months"] == POD24_MONTHS
    assert result["landmark_months"] == POD24_MONTHS

    groups = {g["key"]: g for g in result["groups"]}
    assert groups["pod24"]["count"] == 2
    assert groups["no_pod24"]["count"] == 1
    assert groups["unevaluable"]["count"] == 1
    # All pcts share one denominator — the full classified population
    assert groups["pod24"]["pct"] == 50.0
    assert groups["no_pod24"]["pct"] == 25.0
    assert groups["unevaluable"]["pct"] == 25.0

    assert [line["label"] for line in result["os"]] == ["POD24", "No POD24"]
    for line in result["os"]:
        assert {"curve", "n", "median"} <= set(line)


def test_classified_patient_without_os_dates_still_counted():
    """A patient classified POD24 via a PD outcome but lacking death/last_treatment
    must appear in the group count even though they can't enter the KM curve."""
    start = D(2022, 1, 1)
    rows = [
        _row(first_line_start_date=start,
             first_line_end_date=_months_after(start, 12),
             first_line_outcome="Progressive Disease"),
    ]
    result = compute(_FakeQS(rows))

    groups = {g["key"]: g for g in result["groups"]}
    assert groups["pod24"]["count"] == 1
    # ...but the landmark KM analysis (24mo+) has no one to include
    assert result["os"][0]["n"] == 0
    assert result["os"][0]["curve"] == []


def test_os_comparison_is_landmarked_at_24_months():
    """OS times must be shifted to the 24-month landmark so the no-POD24 arm is
    not structurally free of early deaths (naive log-rank would measure the
    classification rule, not survival)."""
    start = D(2022, 1, 1)
    rows = [
        _row(first_line_start_date=start,
             second_line_start_date=_months_after(start, 12),
             death_date=_months_after(start, 36)),
        _row(first_line_start_date=start,
             first_line_outcome="Complete Response",
             last_treatment=_months_after(start, 60)),
    ]
    result = compute(_FakeQS(rows))

    pod24_curve = result["os"][0]["curve"]
    # Died at 36 months → event at 12 months post-landmark
    event_times = [p["time"] for p in pod24_curve if p["time"] > 0]
    assert event_times == [pytest.approx(12.0, abs=0.2)]


def test_patients_not_surviving_to_landmark_excluded_from_os():
    start = D(2022, 1, 1)
    rows = [
        # POD24 patient who dies at 10 months — before the landmark
        _row(first_line_start_date=start,
             death_date=_months_after(start, 10)),
    ]
    result = compute(_FakeQS(rows))

    groups = {g["key"]: g for g in result["groups"]}
    assert groups["pod24"]["count"] == 1
    assert result["os"][0]["n"] == 0  # not in the 24-month landmark analysis


def test_compute_empty_queryset():
    result = compute(_FakeQS([]))
    groups = {g["key"]: g for g in result["groups"]}
    assert all(g["count"] == 0 for g in groups.values())
    assert all(line["n"] == 0 and line["curve"] == [] for line in result["os"])
    assert result["os_p"] is None


# ---------------------------------------------------------------------------
# Uncertainty: POD24 rate CI and hazard ratio
# ---------------------------------------------------------------------------

def _progressed(start, month):
    return _row(first_line_start_date=start,
                first_line_end_date=_months_after(start, month),
                first_line_outcome="Progressive Disease",
                last_treatment=_months_after(start, month + 6))


def _event_free(start, follow_up_months):
    return _row(first_line_start_date=start,
                last_treatment=_months_after(start, follow_up_months))


def test_pod24_rate_is_the_km_estimate_at_24_months():
    """Everyone followed past 24 months: KM equals the simple proportion."""
    start = D(2015, 1, 1)
    rows = [_progressed(start, 10) for _ in range(3)] + [_event_free(start, 48) for _ in range(9)]
    rate = compute(_FakeQS(rows))["pod24_rate"]
    assert (rate["count"], rate["n"], rate["pct"]) == (3, 12, 25.0)
    assert rate["ci_low"] < 25.0 < rate["ci_high"]
    assert rate["ci_high"] - rate["ci_low"] > 30      # n = 12 -> wide interval


def test_pod24_rate_is_not_inflated_by_short_follow_up():
    """Regression: a recently treated cohort — 15 early progressors, 80 patients
    event-free but followed < 24 months, 5 event-free past 24 months. Counting
    only "evaluable" patients gives 15/20 = 75%; the censored patients were at
    risk while observed and must hold the estimate down."""
    start = D(2015, 1, 1)
    rows = (
        [_progressed(start, 6 + i) for i in range(15)]             # months 6-20
        + [_event_free(start, 22) for _ in range(80)]
        + [_event_free(start, 40) for _ in range(5)]
    )
    result = compute(_FakeQS(rows))
    rate = result["pod24_rate"]
    assert (rate["count"], rate["n"]) == (15, 100)
    assert rate["pct"] == 15.0                          # not 75.0
    assert rate["ci_low"] < 15.0 < rate["ci_high"] < 30
    # the group tiles still report the classification counts
    assert {g["key"]: g["count"] for g in result["groups"]} == {
        "pod24": 15, "no_pod24": 5, "unevaluable": 80,
    }


def test_pod24_rate_ignores_progression_after_24_months():
    start = D(2015, 1, 1)
    rows = [_progressed(start, 30) for _ in range(4)] + [_event_free(start, 60) for _ in range(8)]
    rate = compute(_FakeQS(rows))["pod24_rate"]
    assert (rate["count"], rate["pct"]) == (0, 0.0)
    assert rate["ci_low"] is None and rate["ci_high"] is None   # no event yet: no interval


def test_pod24_rate_flags_too_few_events(settings):
    start = D(2015, 1, 1)
    rows = [_progressed(start, 10) for _ in range(3)] + [_event_free(start, 48) for _ in range(9)]
    assert compute(_FakeQS(rows))["pod24_rate"]["low_n"] is True     # 3 events < 10
    settings.KM_MIN_EVENTS = 3
    assert compute(_FakeQS(rows))["pod24_rate"]["low_n"] is False


def test_pod24_hazard_ratio_is_against_the_no_pod24_group():
    start = D(2010, 1, 1)
    rows = (
        # POD24: progressed at 10 mo, died 30-41 mo
        [_row(first_line_start_date=start,
              first_line_end_date=_months_after(start, 10),
              first_line_outcome="Progressive Disease",
              death_date=_months_after(start, 30 + i)) for i in range(12)]
        # No POD24: died 34-78 mo (overlaps the POD24 arm after the landmark)
        + [_row(first_line_start_date=start,
                death_date=_months_after(start, 34 + 4 * i)) for i in range(12)]
    )
    result = compute(_FakeQS(rows))
    assert len(result["os_hr"]) == 1
    hr = result["os_hr"][0]
    assert (hr["comparison"], hr["reference"]) == ("POD24", "No POD24")
    assert hr["hr"] > 1 and hr["ci_low"] > 1
    assert hr["p_value"] == result["os_p"]


def test_pod24_empty_queryset_has_no_comparison():
    result = compute(_FakeQS([]))
    assert result["os_hr"] == []
    assert result["pod24_rate"]["n"] == 0 and result["pod24_rate"]["ci_low"] is None
