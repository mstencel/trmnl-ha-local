"""Which dashboard view a device request gets."""

from .store import Device

# Update-Source values of a touch-bar or button wake (firmware lib/trmnl/src/logging_parsers.cpp)
TAP_SOURCES = frozenset({"button", "EXT0", "EXT1", "touchpad"})


def choose_view(device: Device, view_count: int, update_source: str | None,
                special_function: str | None, now: float,
                refresh_minutes: int, rotate_minutes: int) -> int:
    if view_count <= 0:
        return 0
    current = device.view_index % view_count
    if special_function == "rewind":
        return (current - 1) % view_count
    if update_source in TAP_SOURCES and (
        device.last_request == 0 or now - device.last_request < refresh_minutes * 60
    ):
        return (current + 1) % view_count
    # Timer, power-on, or a refresh that fell due while the device stayed awake after a tap
    if rotate_minutes > 0 and now - device.view_since >= rotate_minutes * 60:
        return (current + 1) % view_count
    return current
