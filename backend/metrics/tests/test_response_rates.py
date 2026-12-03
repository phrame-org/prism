from collections import Counter

from metrics.services.response_rates import compute


class _FakeQS:
    """Supports the exclude().values().annotate().order_by() chain used by
    response_rates — annotate() groups the rows and counts them."""

    def __init__(self, rows, fields=None):
        self._rows = rows
        self._fields = fields

    def filter(self, *args, **kwargs):
        return self

    def exclude(self, *args, **kwargs):
        rows = self._rows
        for key, value in kwargs.items():
            field, _, lookup = key.partition("__")
            if lookup == "isnull":
                rows = [r for r in rows if r.get(field) is not None]
            elif lookup == "exact":
                rows = [r for r in rows if r.get(field) != value]
        return _FakeQS(rows, self._fields)

    def values(self, *fields):
        return _FakeQS(self._rows, fields)

    def annotate(self, **_kwargs):
        counts = Counter(tuple(r.get(f) for f in self._fields) for r in self._rows)
        return _FakeQS(
            [dict(zip(self._fields, key), n=n) for key, n in counts.items()],
            self._fields,
        )

    def order_by(self, *_args):
        return self._rows


def _patients(therapy, outcome, n):
    return [{
        "first_line_therapy": therapy, "first_line_outcome": outcome,
        "second_line_therapy": None, "second_line_outcome": None,
        "later_therapy": None, "later_outcome": None,
    } for _ in range(n)]


def _first_line(rows):
    return {r["therapy"]: r for r in compute(_FakeQS(rows))["first_line"]}


def test_orr_carries_wilson_ci():
    rows = _patients("BR", "Complete Response", 12) + _patients("BR", "Progressive Disease", 8)
    br = _first_line(rows)["BR"]
    assert br["total"] == 20
    assert br["orr_pct"] == 60.0
    orr = br["orr"]
    assert (orr["count"], orr["n"], orr["pct"]) == (12, 20, 60.0)
    assert (orr["ci_low"], orr["ci_high"]) == (38.7, 78.1)
    assert orr["low_n"] is False


def test_thin_regimen_is_flagged_and_its_interval_is_wide():
    rows = _patients("R-CHOP", "Partial Response", 3)
    orr = _first_line(rows)["R-CHOP"]["orr"]
    assert orr["pct"] == 100.0
    assert orr["ci_low"] < 50          # 3/3 responders is weak evidence
    assert orr["low_n"] is True


def test_unknown_outcomes_stay_in_the_denominator():
    rows = _patients("BR", "Complete Response", 5) + _patients("BR", None, 5)
    orr = _first_line(rows)["BR"]["orr"]
    assert (orr["count"], orr["n"]) == (5, 10)


def test_empty_queryset():
    assert compute(_FakeQS([])) == {"first_line": [], "second_line": [], "later_line": []}
