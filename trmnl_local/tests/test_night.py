from datetime import datetime, timezone

from app.night import night_until, rendering_paused


def at(h, m, day=22):
    return datetime(2026, 12, day, h, m, tzinfo=timezone.utc)


def test_window_across_midnight():
    assert night_until(at(22, 0), "22:00", "06:00") == at(6, 0, 23)
    assert night_until(at(23, 59), "22:00", "06:00") == at(6, 0, 23)
    assert night_until(at(2, 30), "22:00", "06:00") == at(6, 0)
    assert night_until(at(5, 59), "22:00", "06:00") == at(6, 0)


def test_daytime_is_not_night():
    assert night_until(at(6, 0), "22:00", "06:00") is None
    assert night_until(at(12, 0), "22:00", "06:00") is None
    assert night_until(at(21, 59), "22:00", "06:00") is None


def test_window_within_one_day():
    assert night_until(at(1, 30), "01:00", "05:00") == at(5, 0)
    assert night_until(at(23, 0), "01:00", "05:00") is None


def test_off_when_empty_equal_or_invalid():
    assert night_until(at(23, 0), "", "06:00") is None
    assert night_until(at(23, 0), "22:00", "") is None
    assert night_until(at(23, 0), "22:00", "22:00") is None
    assert night_until(at(23, 0), "25:00", "06:00") is None
    assert night_until(at(23, 0), "late", "06:00") is None



def test_rendering_pauses_at_night_and_resumes_before_morning():
    assert not rendering_paused(at(21, 59), "22:00", "06:00")   # last renders before the night
    assert rendering_paused(at(22, 0), "22:00", "06:00")
    assert rendering_paused(at(5, 54), "22:00", "06:00")
    assert not rendering_paused(at(5, 56), "22:00", "06:00")    # fresh images for the 06:00 wake
    assert not rendering_paused(at(12, 0), "22:00", "06:00")
    assert not rendering_paused(at(23, 0), "", "06:00")
