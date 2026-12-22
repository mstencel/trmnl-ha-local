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
        e.settings = Settings(access_token="t", dashboard="d", pairing_mode=pairing_mode)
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
