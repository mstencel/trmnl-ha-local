"""Which screen the images are made for: size, colors and the largest image the device accepts."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Screen:
    width: int
    height: int
    palette: str  # a key of PALETTES
    max_bytes: int  # the firmware's MAX_IMAGE_SIZE for the board


def _grays(levels: int) -> list[tuple[int, int, int]]:
    return [(g, g, g) for g in (round(i * 255 / (levels - 1)) for i in range(levels))]


# Exact colors the firmware maps to each panel color (src/color_reduce.cpp: GetBWRPixel, GetBWYRPixel,
# iSpectraRGB); the add-on dithers to them, since the firmware only picks the nearest color.
PALETTES: dict[str, list[tuple[int, int, int]]] = {
    "gray2": _grays(2),
    "gray4": _grays(4),
    "gray16": _grays(16),
    "bwr": [(0, 0, 0), (255, 255, 255), (255, 0, 0)],
    "bwry": [(0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0)],
    "spectra6": [(0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0), (0, 0, 255), (0, 255, 0)],
}

PSRAM_MAX = 750_000  # boards with PSRAM (include/config.h)
NO_PSRAM_MAX = 90_000  # ESP32-C3 boards like the OG
FRAME_MAX = 5_500_000

PRESETS = {
    "x": Screen(1872, 1404, "gray16", PSRAM_MAX),
    "og": Screen(800, 480, "gray4", NO_PSRAM_MAX),
    "bwry": Screen(800, 480, "bwry", NO_PSRAM_MAX),
}
DEFAULT = PRESETS["x"]

# The firmware's DEVICE_MODEL (sent as the Model header) -> palette and image size limit
MODELS = {
    "x": ("gray16", PSRAM_MAX),
    "lilygo_t5pro": ("gray16", PSRAM_MAX),
    "m5_papers3": ("gray16", PSRAM_MAX),
    "sensoria_s3": ("gray16", PSRAM_MAX),
    "sensoria_c5": ("gray16", PSRAM_MAX),
    "og": ("gray4", NO_PSRAM_MAX),
    "og_4clr": ("bwry", NO_PSRAM_MAX),
    "trmnl_frame": ("spectra6", FRAME_MAX),
}
UNKNOWN_MODEL = ("gray4", NO_PSRAM_MAX)  # safe for any TRMNL firmware board


def screen_from_report(report: Mapping[str, str]) -> Screen | None:
    """The screen a device described when it checked in, or None if it didn't say its size."""
    width, height = report.get("Width", ""), report.get("Height", "")
    if not (width.isdigit() and height.isdigit()) or int(width) == 0 or int(height) == 0:
        return None
    palette, max_bytes = MODELS.get(report.get("Model", ""), UNKNOWN_MODEL)
    return Screen(int(width), int(height), palette, max_bytes)


def resolve_screen(settings, devices: Iterable) -> Screen:
    if settings.screen in PRESETS:
        return PRESETS[settings.screen]
    if settings.screen == "custom":
        return Screen(settings.custom_width, settings.custom_height, settings.custom_palette,
                      settings.custom_max_kb * 1000)
    # auto: the most recently seen device that reported its screen
    for device in sorted(devices, key=lambda d: d.last_request, reverse=True):
        screen = screen_from_report(device.headers)
        if screen:
            return screen
    return DEFAULT


def auto_zoom(screen: Screen) -> float:
    """Dense screens (the X, the Frame) need the dashboard enlarged to stay readable."""
    return 2.0 if max(screen.width, screen.height) >= 1500 else 1.0
