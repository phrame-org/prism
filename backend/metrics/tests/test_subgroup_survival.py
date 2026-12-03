import datetime
import pytest
from unittest.mock import patch, MagicMock
from metrics.services.subgroup_survival import compute


D = datetime.date


# ---------------------------------------------------------------------------
# Minimal FakeQS supporting the ORM calls made by os_km / pfs_km / stage split
# ---------------------------------------------------------------------------

class _FakeQS:
    def __init__(self, rows):
        self._rows = list(rows)

    # --- queryset methods used by subgroup splitting ---

    def filter(self, *args, **kwargs):
        if not kwargs:  # Q-object call — keep passthrough
            return self
        rows = self._rows
        for key, val in kwargs.items():
            rows = [r for r in rows if r.get(key) == val]
        return _FakeQS(rows)

    def exclude(self, *args, **kwargs):
        if not kwargs:  # Q-object call — keep passthrough
            return self
        rows = self._rows
        for key, val in kwargs.items():
            if key.endswith("__isnull"):
                field = key[: -len("__isnull")]
                rows = [r for r in rows if (r.get(field) is None) != val]
            else:
                rows = [r for r in rows if r.get(key) != val]
        return _FakeQS(rows)

    def values_list(self, field, flat=False):
        return _FakeValuesList([r.get(field) for r in self._rows])

    # --- queryset methods used by os_km / pfs_km ---

    def count(self):
        return len(self._rows)

    def values(self, *_fields):
        return self._rows


class _FakeValuesList(list):
    def distinct(self):
        seen = set()
        result = []
        for v in self:
            if v not in seen and v is not None:
                seen.add(v)
                result.append(v)
        return _FakeValuesList(result)

    def order_by(self, *_fields):
        return _FakeValuesList(sorted(self, key=lambda x: (x is None, x)))


def _os_row(start, end=None, death=None, last_tx=None):
    return {
        "first_line_start_date": start,
        "death_date":            death,
        "last_treatment":        last_tx or end,
        "first_line_end_date":   None,
        "first_line_outcome":    None,
        "second_line_end_date":  None,
        "second_line_outcome":   None,
        "later_end_date":        None,
        "later_outcome":         None,
        "second_line_start_date": None,
    }


# ---------------------------------------------------------------------------
# compute() — structure checks
# ---------------------------------------------------------------------------

def _make_stage_qs(stages):
    """Build a FakeQS where each row has a 'stage' field and minimal survival fields."""
    rows = []
    for stage in stages:
        row = _os_row(D(2020, 1, 1), last_tx=D(2022, 1, 1))
        row["stage"] = stage
        # Provide these so the now-real _FakeQS.exclude logic doesn't filter the rows
        row["cytogenic_markers"] = "del(17p)"
        row["stem_cell_transplant_history"] = "Autologous SCT"
        row["mrd_status"] = None
        rows.append(row)
    return _FakeQS(rows)


def test_compute_returns_expected_top_level_keys():
    qs = _make_stage_qs(["ISS Stage I", "ISS Stage II"])
    result = compute(qs)

    assert set(result.keys()) == {"by_stage", "by_cytogenetics", "by_sct", "by_mrd"}


def test_compute_each_stratification_has_os_and_pfs():
    qs = _make_stage_qs(["ISS Stage I"])
    result = compute(qs)

    for strat in ("by_stage", "by_cytogenetics", "by_sct", "by_mrd"):
        assert "os"  in result[strat], f"{strat} missing 'os'"
        assert "pfs" in result[strat], f"{strat} missing 'pfs'"


def test_subgroup_os_curves_are_drawable_when_all_patients_are_censored():
    result = compute(_make_stage_qs(["ISS Stage I", "ISS Stage II"]))
    for line in result["by_stage"]["os"]:
        assert line["events"] == 0
        assert len(line["curve"]) == 2
        assert line["curve"][-1]["time"] == 24.0
        assert line["curve"][-1]["survival"] == 1.0
    assert result["by_stage"]["os_p"] is None


def test_compute_subgroup_entries_have_required_fields():
    qs = _make_stage_qs(["ISS Stage I", "ISS Stage II"])
    result = compute(qs)

    for strat in ("by_stage", "by_cytogenetics", "by_sct", "by_mrd"):
        for entry in result[strat]["os"]:
            assert "label"  in entry, f"{strat} entry missing 'label'"
            assert "n"      in entry, f"{strat} entry missing 'n'"
            assert "curve"  in entry, f"{strat} entry missing 'curve'"
            assert "median" in entry, f"{strat} entry missing 'median'"


# ---------------------------------------------------------------------------
# MRD subgroup tests
# ---------------------------------------------------------------------------

def _make_mrd_qs(mrd_values):
    rows = []
    for mrd in mrd_values:
        row = _os_row(D(2020, 1, 1), last_tx=D(2022, 1, 1))
        row["mrd_status"] = mrd
        row["stage"] = None
        row["cytogenic_markers"] = None
        row["stem_cell_transplant_history"] = None
        rows.append(row)
    return _FakeQS(rows)


def test_mrd_subgroups_split_by_distinct_values():
    from metrics.services.subgroup_survival import _mrd_subgroups, _MRD_MIN_N

    # Provide enough rows to clear the min-n threshold
    qs = _make_mrd_qs(["MRD Negative"] * _MRD_MIN_N + ["MRD Positive"] * _MRD_MIN_N)
    subgroups = _mrd_subgroups(qs)

    labels = [label for label, _ in subgroups]
    assert "MRD Negative" in labels
    assert "MRD Positive" in labels


def test_mrd_subgroups_excludes_null_and_empty():
    from metrics.services.subgroup_survival import _mrd_subgroups

    rows = [
        {**_os_row(D(2020, 1, 1), last_tx=D(2022, 1, 1)), "mrd_status": None},
        {**_os_row(D(2020, 1, 1), last_tx=D(2022, 1, 1)), "mrd_status": ""},
        {**_os_row(D(2020, 1, 1), last_tx=D(2022, 1, 1)), "mrd_status": "MRD Negative"},
    ]
    qs = _FakeQS(rows)
    subgroups = _mrd_subgroups(qs)

    labels = [label for label, _ in subgroups]
    assert None not in labels
    assert "" not in labels


def test_mrd_subgroups_empty_when_no_assessments():
    from metrics.services.subgroup_survival import _mrd_subgroups

    rows = [
        {**_os_row(D(2020, 1, 1), last_tx=D(2022, 1, 1)), "mrd_status": None},
        {**_os_row(D(2020, 1, 1), last_tx=D(2022, 1, 1)), "mrd_status": None},
    ]
    qs = _FakeQS(rows)
    subgroups = _mrd_subgroups(qs)

    assert subgroups == []


def test_mrd_subgroups_drops_groups_below_min_n():
    from metrics.services.subgroup_survival import _mrd_subgroups, _MRD_MIN_N

    # Only "MRD Negative" meets the threshold; "MRD Positive" has too few rows
    qs = _make_mrd_qs(["MRD Negative"] * _MRD_MIN_N + ["MRD Positive"] * (_MRD_MIN_N - 1))
    subgroups = _mrd_subgroups(qs)

    labels = [label for label, _ in subgroups]
    assert "MRD Negative" in labels
    assert "MRD Positive" not in labels


def test_by_mrd_in_compute_output():
    from metrics.services.subgroup_survival import _MRD_MIN_N

    qs = _make_mrd_qs(["MRD Negative"] * _MRD_MIN_N + ["MRD Positive"] * _MRD_MIN_N)
    result = compute(qs)

    assert "by_mrd" in result
    assert "os"  in result["by_mrd"]
    assert "pfs" in result["by_mrd"]


# ---------------------------------------------------------------------------
# p-value fields (Feature 1 — log-rank)
# ---------------------------------------------------------------------------

def test_stratification_has_p_value_fields():
    qs = _make_stage_qs(["ISS Stage I", "ISS Stage II"])
    result = compute(qs)

    for strat in ("by_stage", "by_cytogenetics", "by_sct", "by_mrd"):
        assert "os_p"  in result[strat], f"{strat} missing 'os_p'"
        assert "pfs_p" in result[strat], f"{strat} missing 'pfs_p'"


def test_p_value_none_for_single_subgroup():
    """Only one stage present → log-rank requires ≥ 2 groups → os_p must be None."""
    qs = _make_stage_qs(["ISS Stage I"])
    result = compute(qs)
    assert result["by_stage"]["os_p"] is None


def test_p_value_is_float_or_none():
    qs = _make_stage_qs(["ISS Stage I", "ISS Stage II"])
    result = compute(qs)
    p = result["by_stage"]["os_p"]
    assert p is None or (isinstance(p, float) and 0.0 <= p <= 1.0)


# ---------------------------------------------------------------------------
# Hazard ratios between subgroups
# ---------------------------------------------------------------------------

def _dying_stage_qs(stage_deaths):
    """stage_deaths: {stage: [death dates]} — every patient starts 2015-01-01."""
    rows = []
    for stage, deaths in stage_deaths.items():
        for death in deaths:
            row = _os_row(D(2015, 1, 1), death=death)
            row["stage"] = stage
            row["cytogenic_markers"] = "del(17p)"
            row["stem_cell_transplant_history"] = "Autologous SCT"
            row["mrd_status"] = None
            rows.append(row)
    return _FakeQS(rows)


def test_stage_hazard_ratios_are_against_the_first_stage():
    qs = _dying_stage_qs({
        "ISS Stage I":   [D(2024 + i // 4, 1 + i % 12, 1) for i in range(12)],
        "ISS Stage III": [D(2016 + i, 6, 1) for i in range(12)],     # 2016-2027, overlapping
    })
    by_stage = compute(qs)["by_stage"]

    assert len(by_stage["os_hr"]) == 1
    hr = by_stage["os_hr"][0]
    assert (hr["comparison"], hr["reference"]) == ("ISS Stage III", "ISS Stage I")
    assert hr["hr"] > 1
    assert hr["ci_low"] < hr["hr"] < hr["ci_high"]
    assert hr["p_value"] == by_stage["os_p"]
    assert by_stage["pfs_hr"][0]["reference"] == "ISS Stage I"


def test_single_subgroup_has_no_hazard_ratio():
    by_stage = compute(_make_stage_qs(["ISS Stage I"] * 4))["by_stage"]
    assert by_stage["os_hr"] == []
    assert by_stage["pfs_hr"] == []


def test_subgroup_lines_carry_uncertainty_fields():
    by_stage = compute(_make_stage_qs(["ISS Stage I"] * 4))["by_stage"]
    line = by_stage["os"][0]
    assert line["low_events"] is True          # 4 patients, nobody died
    assert line["at_risk_monthly"][0] == 4
    assert "median_ci_lower" in line and "median_ci_upper" in line


# ---------------------------------------------------------------------------
# Splits defined after treatment start: no hazard ratios (immortal-time bias)
# ---------------------------------------------------------------------------

def _two_group_qs():
    """Two groups on every split, each with overlapping deaths — hazard ratios
    are computable on all four stratifications."""
    rows = []
    groups = (
        ("ISS Stage I", "t(11;14)", "None", "MRD Negative",
         [D(2024 + i // 4, 1 + i % 12, 1) for i in range(12)]),
        ("ISS Stage III", "del(17p)", "Autologous SCT", "MRD Positive",
         [D(2016 + i, 6, 1) for i in range(12)]),
    )
    for stage, cyto, sct, mrd, deaths in groups:
        for death in deaths:
            row = _os_row(D(2015, 1, 1), death=death)
            row.update(stage=stage, cytogenic_markers=cyto,
                       stem_cell_transplant_history=sct, mrd_status=mrd)
            rows.append(row)
    return _FakeQS(rows)


def test_post_baseline_splits_report_no_hazard_ratios_and_say_why():
    """SCT and MRD status are established after first-line start: patients had
    to survive long enough to be classified, so a hazard ratio from first-line
    start would be biased. The curves and the overall p-value stay."""
    result = compute(_two_group_qs())

    assert result["by_mrd"]["not_comparable"] == ["MRD status"]
    assert result["by_mrd"]["os_hr"] == [] and result["by_mrd"]["pfs_hr"] == []
    assert len(result["by_mrd"]["os"]) == 2            # both curves still drawn
    assert result["by_mrd"]["os_p"] is not None        # p-value badge unchanged

    assert result["by_sct"]["not_comparable"] == ["stem cell transplant"]
    assert result["by_sct"]["os_hr"] == [] and result["by_sct"]["pfs_hr"] == []


def test_baseline_splits_keep_their_hazard_ratios():
    result = compute(_two_group_qs())
    assert result["by_stage"]["not_comparable"] == []
    assert len(result["by_stage"]["os_hr"]) == 1 and len(result["by_stage"]["pfs_hr"]) == 1
    assert result["by_stage"]["os_hr"][0]["rmst"] is not None
    assert result["by_cytogenetics"]["not_comparable"] == []


def test_median_follow_up_is_reported_on_os_lines_only():
    by_stage = compute(_two_group_qs())["by_stage"]
    assert all("median_follow_up" in line for line in by_stage["os"])
    assert all("median_follow_up" not in line for line in by_stage["pfs"])
