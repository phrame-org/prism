from analytics_project.settings import _env_threshold


def test_threshold_defaults_when_unset(monkeypatch):
    monkeypatch.delenv("KM_MIN_EVENTS", raising=False)
    assert _env_threshold("KM_MIN_EVENTS", 10) == 10


def test_threshold_reads_the_environment(monkeypatch):
    monkeypatch.setenv("KM_MIN_EVENTS", "25")
    assert _env_threshold("KM_MIN_EVENTS", 10) == 25


def test_blank_or_invalid_threshold_falls_back_instead_of_crashing(monkeypatch):
    for bad in ("", "  ", "ten", "1.5"):
        monkeypatch.setenv("KM_MIN_EVENTS", bad)
        assert _env_threshold("KM_MIN_EVENTS", 10) == 10


def test_threshold_cannot_be_disabled_with_zero_or_negative(monkeypatch):
    for low in ("0", "-3"):
        monkeypatch.setenv("KM_MIN_EVENTS", low)
        assert _env_threshold("KM_MIN_EVENTS", 10) == 1
