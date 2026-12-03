"""
Median follow-up (reverse Kaplan-Meier) is only follow-up on the
overall-survival clock, where censoring means "last known alive". These tests
pin which services ask km_result for it.
"""
import datetime
from unittest.mock import patch

from metrics.services import dor, pathway_outcomes, pod24, survival, transformation, ttnt
from metrics.services import km_utils

D = datetime.date


class _FakeQS:
    def __init__(self, rows=()):
        self._rows = list(rows)

    def filter(self, *args, **kwargs):
        return self

    def exclude(self, *args, **kwargs):
        return self

    def values(self, *fields):
        return self._rows

    def values_list(self, *fields, flat=False):
        return []

    def distinct(self):
        return self

    def order_by(self, *args):
        return self

    def count(self):
        return len(self._rows)


def _follow_up_flags(module, call):
    """Run `call` and return the follow_up argument of each km_result call the module made."""
    flags = []

    def spy(times_events, follow_up=False):
        flags.append(follow_up)
        return km_utils.km_result(times_events, follow_up=follow_up)

    name = "_km_result" if hasattr(module, "_km_result") else "km_result"
    with patch.object(module, name, spy):
        call()
    return flags


def _patient(months, died, first_line_end=6):
    start = D(2018, 1, 1)
    end = start + datetime.timedelta(days=int(months * 30.44))
    return {
        "first_line_start_date": start,
        "first_line_end_date": start + datetime.timedelta(days=int(first_line_end * 30.44)),
        "first_line_outcome": "Complete Response",
        "second_line_start_date": None, "second_line_end_date": None, "second_line_outcome": None,
        "later_end_date": None, "later_outcome": None,
        "death_date": end if died else None,
        "last_treatment": None if died else end,
    }


# 12 deaths, 12 alive at 40-51 months; everyone's first line ended at month 6
_COHORT = _FakeQS([_patient(m, True) for m in range(10, 22)] + [_patient(m, False) for m in range(40, 52)])


def test_main_survival_chart_reports_follow_up_for_os_only():
    result = survival.compute(_COHORT)
    assert result["os"]["median_follow_up"] == 45.0
    # EFS censors at the end of first line: reverse KM there would report
    # first-line duration (6 months) and call it follow-up.
    assert result["efs"]["n"] == 24
    assert "median_follow_up" not in result["efs"]
    assert "median_follow_up" not in result["pfs"]


def test_landmark_os_reports_follow_up_measured_from_the_landmark():
    result = survival.landmark_os_km(_COHORT, landmark_months=6.0)
    assert result["median_follow_up"] == 39.0          # 45 months, less the 6-month landmark


def test_os_clock_services_opt_in():
    assert _follow_up_flags(survival, lambda: survival.compute(_FakeQS())) == [True, False, False]
    assert _follow_up_flags(survival, lambda: survival.landmark_os_km(_FakeQS())) == [True]
    assert _follow_up_flags(pod24, lambda: pod24.compute(_FakeQS())) == [True, True]
    assert _follow_up_flags(transformation, lambda: transformation.compute(_FakeQS())) == [True]


def test_pathway_os_opts_in():
    rows = [{
        **_patient(m, m % 2 == 0),
        "first_line_therapy": "BR", "second_line_therapy": "R-CHOP",
        "second_line_start_date": D(2018, 9, 1),
    } for m in range(12, 12 + pathway_outcomes.MIN_N + 2)]
    flags = _follow_up_flags(pathway_outcomes, lambda: pathway_outcomes.compute(_FakeQS(rows)))
    assert flags == [True]


def test_non_os_clocks_never_report_follow_up():
    """TTNT and DOR censor at the next line / last contact on their own clocks."""
    for module in (ttnt, dor):
        flags = _follow_up_flags(module, lambda: module.compute(_FakeQS()))
        assert flags and not any(flags)
