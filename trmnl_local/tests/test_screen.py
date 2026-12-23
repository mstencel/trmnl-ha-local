from app.config import Settings
from app.screen import PALETTES, PRESETS, Screen, auto_zoom, resolve_screen, screen_from_report
from app.store import Device


def settings(**options):
    return Settings(access_token="t", dashboard="d", **options)


def device(model, width, height, last_request):
    d = Device("AA", "k", "ABCDEF")
    d.headers = {"Model": model, "Width": str(width), "Height": str(height)}
    d.last_request = last_request
    return d


def test_palettes():
    assert len(PALETTES["gray16"]) == 16 and len(PALETTES["gray4"]) == 4 and len(PALETTES["gray2"]) == 2
    assert PALETTES["bwry"] == [(0, 0, 0), (255, 255, 255), (255, 255, 0), (255, 0, 0)]
    assert len(PALETTES["spectra6"]) == 6 and (0, 0, 255) in PALETTES["spectra6"]


def test_presets():
    assert PRESETS["x"] == Screen(1872, 1404, "gray16", 750_000)
    assert PRESETS["og"] == Screen(800, 480, "gray4", 90_000)
    assert PRESETS["bwry"] == Screen(800, 480, "bwry", 90_000)


def test_screen_from_report_knows_trmnl_models():
    assert screen_from_report({"Model": "x", "Width": "1872", "Height": "1404"}) == PRESETS["x"]
    assert screen_from_report({"Model": "og", "Width": "800", "Height": "480"}) == PRESETS["og"]
    assert screen_from_report({"Model": "og_4clr", "Width": "800", "Height": "480"}) == PRESETS["bwry"]
    frame = screen_from_report({"Model": "trmnl_frame", "Width": "1600", "Height": "1200"})
    assert frame == Screen(1600, 1200, "spectra6", 5_500_000)


def test_unknown_model_gets_safe_defaults_and_no_report_gives_none():
    assert screen_from_report({"Model": "diy", "Width": "400", "Height": "300"}) == Screen(400, 300, "gray4", 90_000)
    assert screen_from_report({"Model": "x"}) is None
    assert screen_from_report({}) is None


def test_auto_uses_the_most_recently_seen_device():
    devices = [device("x", 1872, 1404, 100.0), device("og_4clr", 800, 480, 200.0)]
    assert resolve_screen(settings(), devices) == PRESETS["bwry"]
    assert resolve_screen(settings(), []) == PRESETS["x"]


def test_fixed_and_custom_screens():
    assert resolve_screen(settings(screen="og"), [device("x", 1872, 1404, 1.0)]) == PRESETS["og"]
    custom = settings(screen="custom", custom_width=640, custom_height=384, custom_palette="bwr",
                      custom_max_kb=48)
    assert resolve_screen(custom, []) == Screen(640, 384, "bwr", 48_000)


def test_auto_zoom():
    assert auto_zoom(PRESETS["x"]) == 2.0
    assert auto_zoom(PRESETS["og"]) == 1.0
    assert auto_zoom(Screen(1600, 1200, "spectra6", 5_500_000)) == 2.0
