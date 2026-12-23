"""The add-on's options, as Home Assistant writes them to /data/options.json."""

import dataclasses
import json
from urllib.parse import urlsplit

ORIENTATIONS = ("landscape", "portrait", "landscape_flipped", "portrait_flipped")
CORNERS = ("bottom_right", "bottom_left", "top_right", "top_left")
SCREENS = ("auto", "x", "og", "bwry", "custom")
PALETTE_NAMES = ("gray2", "gray4", "gray16", "bwr", "bwry", "spectra6")
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    access_token: str
    dashboard: str
    views: list[str] = field(default_factory=list)  # [] = all views of the dashboard
    refresh_minutes: int = 5
    rotate_minutes: int = 0  # 0 = no automatic rotation
    pairing_mode: bool = True
    theme: str = ""
    dark_mode: bool = False
    render_seconds: int = 60
    night_start: str = "22:00"  # "" = night mode off
    night_end: str = "06:00"
    night_view: str = ""  # a view shown at night only; "" = keep the current view
    refresh_minutes_charging: int = 0  # 0 = same as refresh_minutes
    low_battery_percent: int = 15  # 0 = no warning on the screen
    show_updated: bool = False  # "Updated HH:MM" in a corner; redraws the screen on every wake
    updated_position: str = "bottom_right"  # which corner, as the screen hangs
    settle_seconds: float = 1.5  # wait after the page loads, for cards that draw late
    view_entity: str = ""  # an entity whose state, if it names a view, picks the view shown
    refresh_entity: str = ""  # an entity whose number (> 0) sets the daytime refresh in minutes
    orientation: str = "landscape"  # landscape, portrait, landscape_flipped, portrait_flipped
    screen: str = "auto"  # auto (what the device reports), x, og, bwry, custom
    custom_width: int = 800  # the custom_* options apply only with screen: custom
    custom_height: int = 480
    custom_palette: str = "gray4"  # gray2, gray4, gray16, bwr, bwry, spectra6
    custom_max_kb: int = 90
    zoom: float = 0.0  # CSS px -> panel px; 0 = automatic (2 on the X, 1 on 800x480 screens)


def dashboard_path(value: str) -> str:
    """The dashboard's URL path, also from a pasted address like http://ha:8123/my-dash/0."""
    value = value.strip()
    path = urlsplit(value).path if "://" in value else value
    return path.strip("/").split("/")[0]


def load_settings(path: str = "/data/options.json") -> Settings:
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    known = {f.name for f in dataclasses.fields(Settings)}
    values = {k: v for k, v in raw.items() if k in known}
    if values.get("orientation") not in ORIENTATIONS:
        values.pop("orientation", None)
    if values.get("screen") not in SCREENS:
        values.pop("screen", None)
    if values.get("custom_palette") not in PALETTE_NAMES:
        values.pop("custom_palette", None)
    if values.get("updated_position") not in CORNERS:
        values.pop("updated_position", None)
    if "dashboard" in values:
        values["dashboard"] = dashboard_path(values["dashboard"])
    return Settings(**values)
