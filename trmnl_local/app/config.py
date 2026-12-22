"""The add-on's options, as Home Assistant writes them to /data/options.json."""

import dataclasses
import json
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
    zoom: float = 2.0  # CSS px -> panel px; 1.0 makes HA's text about 1.6 mm tall on the 227 dpi panel


def load_settings(path: str = "/data/options.json") -> Settings:
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    known = {f.name for f in dataclasses.fields(Settings)}
    return Settings(**{k: v for k, v in raw.items() if k in known})
