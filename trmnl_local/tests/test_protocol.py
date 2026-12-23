import asyncio
import io
import json

import pytest
from PIL import Image

from app.cache import ViewCache
from app.config import Settings
from app.protocol import create_app
from app.store import DeviceStore

MAC = "AA:BB:CC:DD:EE:FF"


class FakeHa:
    def __init__(self):
        self.pairing_mode_calls = []
        self.notifications = []
        self.states = {}
        self.entity_states = {}
        self.events = []
        self.fail_get_state = False

    async def get_state(self, entity_id):
        if self.fail_get_state:
            raise RuntimeError("HA down")
        return self.entity_states.get(entity_id)

    async def fire_event(self, event_type, data):
        self.events.append((event_type, data))

    async def set_pairing_mode(self, on):
        self.pairing_mode_calls.append(on)

    async def notify(self, title, message):
        self.notifications.append((title, message))

    async def set_state(self, entity_id, state, attributes):
        self.states[entity_id] = state


class Env:
    bodies: list


@pytest.fixture
def env(tmp_path, aiohttp_client):
    async def make(pairing_mode=True, views=("home", "energy"), fill=True):
        e = Env()
        e.bodies = []
        e.settings = Settings(access_token="t", dashboard="d", pairing_mode=pairing_mode,
                              night_start="")  # night mode has its own tests
        e.store = DeviceStore(str(tmp_path / "devices.json"))
        e.cache = ViewCache()
        if fill:
            for v in views:
                e.cache.put(v, f"png-{v}".encode())
        e.ha = FakeHa()
        e.now = [10_000.0]
        e.client = await aiohttp_client(create_app(
            e.settings, e.store, e.cache, e.ha, lambda: list(views), clock=lambda: e.now[0]))

        async def get_json(path, **headers):
            resp = await e.client.get(path, headers=headers)
            body = await resp.json() if resp.status == 200 else None
            e.bodies.append(body)
            return resp.status, body
        e.get_json = get_json
        return e
    return make


async def pair(e):
    status, body = await e.get_json("/api/setup", ID=MAC)
    assert status == 200 and body["status"] == 200
    return body["api_key"]


def device_headers(key, **extra):
    return {"ID": MAC, "Access-Token": key, **extra}


def assert_never_resets(bodies):
    for b in bodies:
        if b:
            assert b.get("status") != 500 and b.get("reset_firmware") is not True
            assert b.get("update_firmware") is not True


async def test_setup_pairs_and_turns_pairing_off(env):
    e = await env()
    key = await pair(e)
    status, body = await e.get_json("/api/display", **device_headers(key))
    assert status == 200 and body["status"] == 0
    assert e.ha.pairing_mode_calls == [False]
    assert e.ha.notifications and MAC in e.ha.notifications[0][1]
    _, again = await e.get_json("/api/setup", ID="11:22:33:44:55:66")
    assert again["status"] == 404 and "api_key" not in again
    assert_never_resets(e.bodies)


async def test_setup_refused_outside_pairing_keeps_record(env):
    e = await env(pairing_mode=False)
    d = e.store.pair(MAC)
    _, body = await e.get_json("/api/setup", ID=MAC)
    assert body["status"] == 404 and "api_key" not in body
    assert e.store.authenticate(MAC, d.api_key) is not None
    assert e.ha.pairing_mode_calls == []


async def test_display_requires_key(env):
    e = await env()
    await pair(e)
    status, _ = await e.get_json("/api/display", **device_headers("wrong"))
    assert status == 401
    status, _ = await e.get_json("/api/display")
    assert status == 401


async def test_display_response_shape(env):
    e = await env()
    key = await pair(e)
    _, body = await e.get_json("/api/display", **device_headers(key, **{"Update-Source": "timer"}))
    fn, _ = e.cache.latest("home")
    host = f"{e.client.server.host}:{e.client.server.port}"
    assert body["status"] == 0
    assert body["filename"] == fn
    assert body["image_url"] == f"http://{host}/images/{fn}"
    assert body["refresh_rate"] == 300
    assert body["reset_firmware"] is False and body["update_firmware"] is False
    assert "action" not in body
    assert_never_resets(e.bodies)


async def test_tap_then_rewind(env):
    e = await env()
    key = await pair(e)
    _, body = await e.get_json("/api/display", **device_headers(key, **{"Update-Source": "button"}))
    assert body["filename"] == e.cache.latest("energy")[0]
    e.now[0] += 30
    _, body = await e.get_json("/api/display", **device_headers(
        key, **{"Update-Source": "button", "special_function": "rewind"}))
    assert body["filename"] == e.cache.latest("home")[0]
    assert body["action"] == "guest_mode"
    assert e.store.get(MAC).view_index == 0 and e.store.get(MAC).last_request == e.now[0]


async def test_display_without_cached_image_serves_text_screen(env):
    e = await env(fill=False)
    key = await pair(e)
    _, body = await e.get_json("/api/display", **device_headers(key))
    assert body["status"] == 0
    resp = await e.client.get(f"/images/{body['filename']}", headers=device_headers(key))
    assert resp.status == 200
    assert Image.open(io.BytesIO(await resp.read())).size == (1872, 1404)


async def test_display_with_no_views_serves_text_screen(env):
    e = await env(views=(), fill=False)
    key = await pair(e)
    _, body = await e.get_json("/api/display", **device_headers(key))
    assert body["status"] == 0 and body["filename"].endswith(".png")


async def test_image_requires_key_and_known_filename(env):
    e = await env()
    key = await pair(e)
    fn, png = e.cache.latest("home")
    assert (await e.client.get(f"/images/{fn}")).status == 401
    assert (await e.client.get("/images/nope.png", headers=device_headers(key))).status == 404
    resp = await e.client.get(f"/images/{fn}", headers=device_headers(key))
    assert resp.status == 200 and resp.content_type == "image/png" and await resp.read() == png


async def test_display_pushes_battery(env):
    e = await env()
    key = await pair(e)
    friendly = e.store.get(MAC).friendly_id.lower()
    await e.get_json("/api/display", **device_headers(key, **{"Percent-Charged": "55"}))
    for _ in range(5):
        await asyncio.sleep(0)
    assert e.ha.states[f"sensor.trmnl_{friendly}_battery"] == "55"


async def test_log_requires_key_and_accepts_json(env):
    e = await env()
    key = await pair(e)
    resp = await e.client.post("/api/log", data=json.dumps({"logs": []}))
    assert resp.status == 401
    resp = await e.client.post("/api/log", data=json.dumps({"logs": [{"m": "x"}]}),
                               headers=device_headers(key, **{"Content-Type": "application/json"}))
    assert resp.status == 200



# --- night mode ---------------------------------------------------------------------------

from datetime import datetime, timezone

from app.imaging import encode_for_device

DAY_GRAYS = {"home": 255, "energy": 170, "night": 0}


def at_utc(h, m=0):
    return datetime(2026, 12, 22, h, m, tzinfo=timezone.utc).timestamp()


@pytest.fixture
def night_env(tmp_path, aiohttp_client):
    async def make(night_view="night", views=("home", "night", "energy"), hour=23, render_now=None,
                   screen=None, **options):
        e = Env()
        e.bodies = []
        options.setdefault("night_start", "22:00")
        e.settings = Settings(access_token="t", dashboard="d", night_end="06:00",
                              night_view=night_view, **options)
        e.store = DeviceStore(str(tmp_path / "devices.json"))
        e.cache = ViewCache()
        for v in views:
            e.cache.put(v, encode_for_device(Image.new("L", (1872, 1404), DAY_GRAYS[v])))
        e.ha = FakeHa()
        e.now = [at_utc(hour)]
        e.client = await aiohttp_client(create_app(
            e.settings, e.store, e.cache, e.ha, lambda: list(views), clock=lambda: e.now[0],
            local_time=lambda t: datetime.fromtimestamp(t, timezone.utc), render_now=render_now,
            **({"screen": screen} if screen else {})))
        e.key = e.store.pair(MAC).api_key

        async def show(**headers):
            resp = await e.client.get("/api/display", headers=device_headers(e.key, **headers))
            body = await resp.json()
            e.bodies.append(body)
            img = await e.client.get(f"/images/{body['filename']}", headers=device_headers(e.key))
            png = Image.open(io.BytesIO(await img.read())).convert("L")
            return body, png
        e.show = show
        return e
    return make


async def test_night_timer_wake_shows_night_view_and_sleeps_until_morning(night_env):
    e = await night_env(hour=23)
    body, png = await e.show(**{"Update-Source": "timer"})
    assert body["refresh_rate"] == 7 * 3600
    assert png.getpixel((10, 10)) == 0                       # the night view
    assert png.crop((0, 1404 - 60, 1872, 1404)).getextrema()[0] == 0  # footer text
    assert png.getpixel((5, 1404 - 36)) == 255               # footer strip background
    assert_never_resets(e.bodies)


async def test_night_tap_shows_day_view_with_footer(night_env):
    e = await night_env(hour=2)
    device = e.store.get(MAC)
    device.last_request = device.view_since = at_utc(22) - 86400  # asleep since last evening
    e.store.save(device)
    body, png = await e.show(**{"Update-Source": "button"})
    assert body["refresh_rate"] == 4 * 3600
    assert png.getpixel((10, 10)) == 255                     # home: the current day view, fresh
    assert png.crop((0, 1404 - 60, 1872, 1404)).getextrema()[0] == 0
    e.now[0] += 5                                            # a second tap while awake moves on
    body, png = await e.show(**{"Update-Source": "button"})
    assert png.getpixel((10, 10)) == 0                       # the next listed view: night


async def test_night_without_night_view_keeps_current_view(night_env):
    e = await night_env(night_view="", views=("home", "energy"), hour=23)
    body, png = await e.show(**{"Update-Source": "timer"})
    assert png.getpixel((10, 10)) == 255 and body["refresh_rate"] == 7 * 3600


async def test_day_views_include_the_night_view(night_env):
    e = await night_env(hour=12)                             # views: home, night, energy
    seen = []
    for _ in range(3):
        e.now[0] += 10
        body, png = await e.show(**{"Update-Source": "button"})
        seen.append(png.getpixel((10, 10)))
        assert body["refresh_rate"] == 300
    assert seen == [0, 170, 255]                             # night, energy, home: views as listed


async def test_night_refresh_rate_at_least_a_minute(night_env):
    e = await night_env(hour=5)
    e.now[0] = at_utc(5, 59) + 50
    body, _ = await e.show(**{"Update-Source": "timer"})
    assert body["refresh_rate"] == 60


# --- picking up a device that already has a key (add-on reinstalled, HA restored) ---------


async def test_display_adopts_unknown_device_in_pairing_mode(env):
    e = await env(pairing_mode=True)
    status, body = await e.get_json("/api/display", **device_headers("key-from-old-install"))
    assert status == 200 and body["status"] == 0
    assert e.ha.pairing_mode_calls == [False] and e.ha.notifications
    status, _ = await e.get_json("/api/display", **device_headers("key-from-old-install"))
    assert status == 200
    other = {"ID": "11:22:33:44:55:66", "Access-Token": "another-key-123"}
    status, _ = await e.get_json("/api/display", **other)
    assert status == 401                                   # pairing is off again
    assert_never_resets(e.bodies)


async def test_display_unknown_device_refused_outside_pairing(env):
    e = await env(pairing_mode=False)
    status, _ = await e.get_json("/api/display", **device_headers("key-from-old-install"))
    assert status == 401
    assert e.store.get(MAC) is None


async def test_display_without_key_is_not_adopted(env):
    e = await env(pairing_mode=True)
    status, _ = await e.get_json("/api/display", ID=MAC)
    assert status == 401
    assert e.store.get(MAC) is None



# --- charging refresh, low battery warning, "updated" label --------------------------------


def dark_in(png, box):
    return png.crop(box).getextrema()[0] < 128


async def test_charging_refreshes_faster_when_enabled(night_env):
    e = await night_env(hour=12, refresh_minutes_charging=1)
    body, _ = await e.show(**{"USB-Connected": "true"})
    assert body["refresh_rate"] == 60
    body, _ = await e.show(**{"USB-Connected": "false", "Battery-Charging": "0"})
    assert body["refresh_rate"] == 300


async def test_charging_refresh_off_by_default(night_env):
    e = await night_env(hour=12)
    body, _ = await e.show(**{"USB-Connected": "true"})
    assert body["refresh_rate"] == 300


async def test_night_sleep_wins_over_charging_refresh(night_env):
    e = await night_env(hour=23, refresh_minutes_charging=1)
    body, _ = await e.show(**{"Update-Source": "timer", "USB-Connected": "true"})
    assert body["refresh_rate"] == 7 * 3600


async def test_low_battery_adds_footer(night_env):
    e = await night_env(hour=12)
    body, png = await e.show(**{"Percent-Charged": "12", "USB-Connected": "false"})
    assert body["filename"] != e.cache.latest("home")[0]
    assert dark_in(png, (0, 1404 - 60, 1872, 1404))
    assert png.getpixel((10, 10)) == 255


async def test_no_warning_above_threshold_or_while_charging(night_env):
    e = await night_env(hour=12)
    body, _ = await e.show(**{"Percent-Charged": "50"})
    assert body["filename"] == e.cache.latest("home")[0]
    body, _ = await e.show(**{"Percent-Charged": "12", "USB-Connected": "true"})
    assert body["filename"] == e.cache.latest("home")[0]


async def test_low_battery_warning_can_be_turned_off(night_env):
    e = await night_env(hour=12, low_battery_percent=0)
    body, _ = await e.show(**{"Percent-Charged": "3"})
    assert body["filename"] == e.cache.latest("home")[0]


async def test_show_updated_adds_corner_label(night_env):
    e = await night_env(hour=12, show_updated=True)
    body, png = await e.show()
    assert body["filename"] != e.cache.latest("home")[0]
    assert dark_in(png, (1872 - 400, 1404 - 80, 1872, 1404))
    assert not dark_in(png, (0, 1404 - 60, 800, 1404))        # no footer strip


async def test_plain_image_by_default(night_env):
    e = await night_env(hour=12)
    body, _ = await e.show()
    assert body["filename"] == e.cache.latest("home")[0]



# --- control from Home Assistant: view and refresh helpers, tap events ---------------------


async def settle():
    for _ in range(5):
        await asyncio.sleep(0)


async def test_view_entity_picks_the_view(night_env):
    e = await night_env(hour=12, view_entity="input_select.trmnl_view")
    e.ha.entity_states["input_select.trmnl_view"] = "energy"
    body, _ = await e.show(**{"Update-Source": "timer"})
    assert body["filename"] == e.cache.latest("energy")[0]
    e.ha.entity_states["input_select.trmnl_view"] = "night"   # the night view may be picked too
    body, _ = await e.show(**{"Update-Source": "timer"})
    assert body["filename"] == e.cache.latest("night")[0]


async def test_view_entity_other_states_mean_normal(night_env):
    e = await night_env(hour=12, view_entity="input_select.trmnl_view")
    e.ha.entity_states["input_select.trmnl_view"] = "auto"
    body, _ = await e.show(**{"Update-Source": "timer"})
    assert body["filename"] == e.cache.latest("home")[0]
    e.ha.fail_get_state = True
    body, _ = await e.show(**{"Update-Source": "timer"})
    assert body["filename"] == e.cache.latest("home")[0]


async def test_refresh_entity_sets_day_refresh(night_env):
    e = await night_env(hour=12, refresh_entity="input_number.trmnl_refresh",
                        refresh_minutes_charging=1)
    e.ha.entity_states["input_number.trmnl_refresh"] = "2.0"
    body, _ = await e.show(**{"USB-Connected": "true"})
    assert body["refresh_rate"] == 120
    for bad in ("0", "unavailable"):
        e.ha.entity_states["input_number.trmnl_refresh"] = bad
        body, _ = await e.show(**{"USB-Connected": "false"})
        assert body["refresh_rate"] == 300


async def test_night_sleep_wins_over_refresh_entity(night_env):
    e = await night_env(hour=23, refresh_entity="input_number.trmnl_refresh")
    e.ha.entity_states["input_number.trmnl_refresh"] = "1"
    body, _ = await e.show(**{"Update-Source": "timer"})
    assert body["refresh_rate"] == 7 * 3600


async def test_taps_fire_events(night_env):
    e = await night_env(hour=12)
    friendly = e.store.get(MAC).friendly_id
    await e.show(**{"Update-Source": "button"})
    e.now[0] += 5
    await e.show(**{"Update-Source": "button", "special_function": "rewind"})
    e.now[0] += 5
    await e.show(**{"Update-Source": "timer"})
    await settle()
    assert e.ha.events == [
        ("trmnl_tap", {"device": friendly, "direction": "next", "view": "night"}),
        ("trmnl_tap", {"device": friendly, "direction": "previous", "view": "home"}),
    ]


async def test_night_tap_renders_on_demand(night_env):
    rendered = []

    async def render_now(view):
        rendered.append(view)
    e = await night_env(hour=2, render_now=render_now)
    device = e.store.get(MAC)
    device.last_request = device.view_since = at_utc(22) - 86400
    e.store.save(device)
    await e.show(**{"Update-Source": "button"})   # first tap after hours asleep: current view
    assert rendered == ["home"]
    e.now[0] += 3600
    await e.show(**{"Update-Source": "timer"})    # not a tap: no on-demand render
    assert rendered == ["home"]


async def test_day_tap_does_not_render_on_demand(night_env):
    rendered = []

    async def render_now(view):
        rendered.append(view)
    e = await night_env(hour=12, render_now=render_now)
    await e.show(**{"Update-Source": "button"})
    assert rendered == []


async def test_report_is_saved_without_the_key(night_env):
    e = await night_env(hour=12)
    await e.show(**{"Percent-Charged": "77", "RSSI": "-60"})
    headers = e.store.get(MAC).headers
    assert headers["Percent-Charged"] == "77" and headers["RSSI"] == "-60"
    assert "Access-Token" not in headers and "ID" not in headers


# --- review fixes: bounded waits, tap detection with changing refresh ----------------------


async def test_hung_helper_read_does_not_stall_the_device(night_env, monkeypatch):
    import time as _time
    from app import protocol
    monkeypatch.setattr(protocol, "HELPER_TIMEOUT", 0.05)
    e = await night_env(hour=12, view_entity="input_select.v", refresh_entity="input_number.r")

    async def hang(entity_id):
        await asyncio.sleep(30)
    e.ha.get_state = hang
    started = _time.monotonic()
    body, _ = await e.show(**{"Update-Source": "timer"})
    assert _time.monotonic() - started < 2
    assert body["filename"] == e.cache.latest("home")[0] and body["refresh_rate"] == 300


async def test_slow_night_render_falls_back_to_cached_image(night_env, monkeypatch):
    import time as _time
    from app import protocol
    monkeypatch.setattr(protocol, "RENDER_WAIT", 0.05)

    async def slow_render(view):
        await asyncio.sleep(30)
    e = await night_env(hour=2, render_now=slow_render)
    device = e.store.get(MAC)
    device.last_request = device.view_since = at_utc(22) - 86400
    e.store.save(device)
    started = _time.monotonic()
    body, png = await e.show(**{"Update-Source": "button"})
    assert _time.monotonic() - started < 2
    assert png.getpixel((10, 10)) == 255                     # home's cached image


async def test_tap_detection_uses_the_interval_the_device_was_given(night_env):
    e = await night_env(hour=12, refresh_entity="input_number.r")
    e.ha.entity_states["input_number.r"] = "15"
    body, _ = await e.show(**{"Update-Source": "timer"})
    assert body["refresh_rate"] == 900
    e.ha.entity_states["input_number.r"] = "2"               # an automation speeds it up
    e.now[0] += 5 * 60                                       # a tap 5 min later, within the 15 given
    body, png = await e.show(**{"Update-Source": "button"})
    assert png.getpixel((10, 10)) == 0                       # moved on to the next view, night


async def test_absurd_refresh_helper_values_are_clamped(night_env):
    e = await night_env(hour=12, refresh_entity="input_number.r")
    for value, expected in (("inf", 300), ("1e400", 300), ("99999", 1440 * 60), ("nan", 300)):
        e.ha.entity_states["input_number.r"] = value
        body, _ = await e.show()
        assert body["refresh_rate"] == expected, value



# --- review minors -------------------------------------------------------------------------


async def test_last_seen_is_the_check_in_time(night_env):
    e = await night_env(hour=12)
    friendly = e.store.get(MAC).friendly_id.lower()
    await e.show(**{"Percent-Charged": "50"})
    await settle()
    expected = datetime.fromtimestamp(e.now[0], timezone.utc).isoformat()
    assert e.ha.states[f"sensor.trmnl_{friendly}_last_seen"] == expected


async def test_device_remembers_what_it_was_shown(night_env):
    e = await night_env(hour=12, view_entity="input_select.v")
    e.ha.entity_states["input_select.v"] = "night"
    await e.show(**{"Update-Source": "timer"})
    assert e.store.get(MAC).shown == "night"


async def test_other_menu_functions_keep_the_view(night_env):
    e = await night_env(hour=12)
    body, png = await e.show(**{"Update-Source": "button", "special_function": "identify"})
    assert png.getpixel((10, 10)) == 255                     # still home
    await settle()
    assert e.ha.events == []



async def test_updated_label_goes_where_configured(night_env):
    e = await night_env(hour=12, show_updated=True, updated_position="top_left")
    _, png = await e.show()
    assert dark_in(png, (0, 0, 400, 80))
    assert not dark_in(png, (1872 - 400, 1404 - 80, 1872, 1404))



# --- other screens -------------------------------------------------------------------------


async def test_status_screen_follows_the_screen(night_env):
    from app.screen import PRESETS
    e = await night_env(hour=12, views=(), night_view="", screen=lambda: PRESETS["og"])
    _, png = await e.show()
    assert png.size == (800, 480)


async def test_screen_report_is_saved(night_env):
    e = await night_env(hour=12)
    await e.show(**{"Model": "og", "Width": "800", "Height": "480"})
    headers = e.store.get(MAC).headers
    assert (headers["Model"], headers["Width"], headers["Height"]) == ("og", "800", "480")


async def test_new_screen_triggers_a_fresh_render(night_env):
    from app.screen import DEFAULT, resolve_screen
    rendered = []

    async def render_now(view):
        rendered.append(view)
    holder = {}
    e = await night_env(hour=12, render_now=render_now,
                        screen=lambda: (resolve_screen(holder["settings"], holder["store"].devices())
                                        if holder else DEFAULT))
    holder.update(settings=e.settings, store=e.store)
    await e.show(**{"Model": "og", "Width": "800", "Height": "480"})
    await settle()
    assert set(rendered) == {"home", "energy", "night"}
    rendered.clear()
    e.now[0] += 400
    await e.show(**{"Model": "og", "Width": "800", "Height": "480"})
    await settle()
    assert rendered == []                                    # same screen: nothing extra


async def test_fixed_screen_warns_when_the_device_reports_another(night_env, caplog):
    from app.screen import PRESETS
    e = await night_env(hour=12, screen=lambda: PRESETS["x"])
    object.__setattr__(e.settings, "screen", "x")
    await e.show(**{"Model": "og", "Width": "800", "Height": "480"})
    await e.show(**{"Model": "og", "Width": "800", "Height": "480"})
    assert caplog.text.count("reports an 800×480 screen") == 1
