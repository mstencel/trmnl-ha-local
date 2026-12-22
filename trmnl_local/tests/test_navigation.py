from app.navigation import choose_view, tap_direction
from app.store import Device


def dev(view_index=1, view_since=1000.0, last_request=1000.0):
    return Device("AA", "k", "ABCDEF", view_index, view_since, last_request)


def pick(device, source, sf, now, rotate=0, count=3, refresh=5):
    return choose_view(device, count, source, sf, now, refresh, rotate)


def test_timer_keeps_view():
    assert pick(dev(), "timer", None, 1300) == 1


def test_timer_rotates_when_due():
    assert pick(dev(), "timer", None, 1000 + 1800, rotate=30) == 2


def test_timer_does_not_rotate_early():
    assert pick(dev(), "timer", None, 1000 + 1799, rotate=30) == 1


def test_tap_moves_next():
    assert pick(dev(), "button", None, 1100) == 2
    assert pick(dev(), "EXT1", None, 1100) == 2


def test_tap_wraps():
    assert pick(dev(view_index=2), "button", None, 1100) == 0


def test_rewind_moves_back_and_wraps():
    assert pick(dev(), "button", "rewind", 1100) == 0
    assert pick(dev(view_index=0), "button", "rewind", 1100) == 2


def test_refresh_due_while_awake_is_not_a_tap():
    assert pick(dev(), "button", None, 1000 + 300) == 1


def test_first_request_tap_counts():
    assert pick(dev(last_request=0.0), "button", None, 5000) == 2


def test_powercycle_keeps_view():
    assert pick(dev(), "powercycle", None, 1100) == 1


def test_missing_source_keeps_view():
    assert pick(dev(), None, None, 1100) == 1


def test_index_beyond_view_count_wraps():
    assert pick(dev(view_index=7), "timer", None, 1100) == 1


def test_no_views():
    assert pick(dev(), "button", None, 1100, count=0) == 0



def test_tap_direction():
    assert tap_direction(dev(), "button", None, 1100, 5) == "next"
    assert tap_direction(dev(), "button", "rewind", 1100, 5) == "previous"
    assert tap_direction(dev(), "timer", None, 1100, 5) is None
    assert tap_direction(dev(), "button", None, 1000 + 300, 5) is None  # refresh due while awake
