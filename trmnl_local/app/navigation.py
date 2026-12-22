"""Which dashboard view a device request gets."""

from .store import Device

# Update-Source values of a touch-bar or button wake (firmware lib/trmnl/src/logging_parsers.cpp)
TAP_SOURCES = frozenset({"button", "EXT0", "EXT1", "touchpad"})


def tap_direction(device: Device, update_source: str | None, special_function: str | None,
                  now: float, refresh_minutes: int) -> str | None:
    """"next" or "previous" if the request is a touch-bar tap, else None."""
    if special_function == "rewind":
        return "previous"
    # A tap comes before the next timer wake; judge by the interval the device was actually given
    window = device.refresh_seconds or refresh_minutes * 60
    if update_source in TAP_SOURCES and (device.last_request == 0 or now - device.last_request < window):
        return "next"
    return None


def choose_view(device: Device, view_count: int, update_source: str | None,
                special_function: str | None, now: float,
                refresh_minutes: int, rotate_minutes: int) -> int:
    if view_count <= 0:
        return 0
    current = device.view_index % view_count
    direction = tap_direction(device, update_source, special_function, now, refresh_minutes)
    if direction == "previous":
        return (current - 1) % view_count
    if direction == "next":
        return (current + 1) % view_count
    # Timer, power-on, or a refresh that fell due while the device stayed awake after a tap
    if rotate_minutes > 0 and now - device.view_since >= rotate_minutes * 60:
        return (current + 1) % view_count
    return current
