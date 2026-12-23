import json

from app.config import load_settings


def test_loads_all_fields(tmp_path):
    p = tmp_path / "options.json"
    p.write_text(json.dumps({
        "access_token": "t", "dashboard": "trmnl", "views": ["home"],
        "refresh_minutes": 10, "rotate_minutes": 30, "pairing_mode": False,
        "theme": "eink", "dark_mode": True, "render_seconds": 120,
    }))
    s = load_settings(str(p))
    assert s.access_token == "t" and s.dashboard == "trmnl"
    assert s.views == ["home"] and s.refresh_minutes == 10 and s.rotate_minutes == 30
    assert s.pairing_mode is False and s.theme == "eink" and s.dark_mode is True
    assert s.render_seconds == 120


def test_missing_optional_fields_use_defaults(tmp_path):
    p = tmp_path / "options.json"
    p.write_text(json.dumps({"access_token": "t", "dashboard": "trmnl"}))
    s = load_settings(str(p))
    assert (s.views, s.refresh_minutes, s.rotate_minutes, s.pairing_mode, s.render_seconds) == ([], 5, 0, True, 60)
    assert (s.theme, s.dark_mode, s.zoom) == ("", False, 0.0)
    assert (s.screen, s.custom_width, s.custom_height, s.custom_palette, s.custom_max_kb) == (
        "auto", 800, 480, "gray4", 90)
    assert (s.night_start, s.night_end, s.night_view) == ("22:00", "06:00", "")
    assert (s.refresh_minutes_charging, s.low_battery_percent, s.show_updated) == (0, 15, False)
    assert (s.settle_seconds, s.view_entity, s.refresh_entity) == (1.5, "", "")


def test_unknown_keys_ignored(tmp_path):
    p = tmp_path / "options.json"
    p.write_text(json.dumps({"access_token": "t", "dashboard": "d", "extra": 1}))
    assert load_settings(str(p)).dashboard == "d"


def test_dashboard_accepts_a_pasted_address(tmp_path):
    p = tmp_path / "options.json"
    for value in ("http://10.1.0.25:8123/dashboard-fotovoltika", "http://ha.local:8123/dashboard-fotovoltika/0",
                  "/dashboard-fotovoltika/", " dashboard-fotovoltika "):
        p.write_text(json.dumps({"access_token": "t", "dashboard": value}))
        assert load_settings(str(p)).dashboard == "dashboard-fotovoltika", value



def test_orientation_default_and_unknown(tmp_path):
    p = tmp_path / "options.json"
    p.write_text(json.dumps({"access_token": "t", "dashboard": "d"}))
    assert load_settings(str(p)).orientation == "landscape"
    p.write_text(json.dumps({"access_token": "t", "dashboard": "d", "orientation": "sideways"}))
    assert load_settings(str(p)).orientation == "landscape"
    p.write_text(json.dumps({"access_token": "t", "dashboard": "d", "orientation": "portrait"}))
    assert load_settings(str(p)).orientation == "portrait"



def test_updated_position_default_and_unknown(tmp_path):
    p = tmp_path / "options.json"
    p.write_text(json.dumps({"access_token": "t", "dashboard": "d"}))
    assert load_settings(str(p)).updated_position == "bottom_right"
    p.write_text(json.dumps({"access_token": "t", "dashboard": "d", "updated_position": "middle"}))
    assert load_settings(str(p)).updated_position == "bottom_right"
    p.write_text(json.dumps({"access_token": "t", "dashboard": "d", "updated_position": "top_left"}))
    assert load_settings(str(p)).updated_position == "top_left"



def test_unknown_custom_palette_falls_back(tmp_path):
    p = tmp_path / "options.json"
    p.write_text(json.dumps({"access_token": "t", "dashboard": "d", "custom_palette": "rainbow"}))
    assert load_settings(str(p)).custom_palette == "gray4"
