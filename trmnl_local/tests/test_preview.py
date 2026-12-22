import pytest

from app.cache import ViewCache
from app.imaging import encode_for_device, text_screen
from app.preview import create_preview_app
from app.store import DeviceStore


@pytest.fixture
def make_client(tmp_path, aiohttp_client):
    async def make(allowed=("127.0.0.1",), stats=None, orientation="landscape"):
        cache = ViewCache()
        cache.put("home", encode_for_device(text_screen("home")))
        store = DeviceStore(str(tmp_path / "d.json"))
        d = store.pair("AA:BB")
        d.headers = {"Percent-Charged": "81"}
        d.shown = "home"
        d.last_request = 1_800_000_000.0
        store.save(d)
        client_rendered = []

        async def render(views):
            client_rendered.extend(views)
        cache.put("a?b", encode_for_device(text_screen("odd")))
        app = create_preview_app(store, cache, lambda: ["home", "<b>x</b>", "a?b"],
                                 lambda: stats or {}, allowed_ips=allowed, orientation=orientation,
                                 render=render)
        client = await aiohttp_client(app)
        client.rendered = client_rendered
        return client, d
    return make


async def test_page_lists_views_with_images(make_client):
    client, _ = await make_client(stats={"home": {"rendered_at": 1_800_000_000.0, "seconds": 2.5,
                                                  "error": None}})
    resp = await client.get("/")
    html = await resp.text()
    assert resp.status == 200
    assert 'src="image/home?' in html and "2.5 s" in html
    img = await client.get("/image/home")
    assert img.status == 200 and img.content_type == "image/png"


async def test_page_shows_errors_and_devices(make_client):
    client, device = await make_client(stats={"home": {"rendered_at": 1.0, "seconds": 30.0,
                                                       "error": "TimeoutError"}})
    html = await (await client.get("/")).text()
    assert "TimeoutError" in html
    assert device.friendly_id in html and "81 %" in html


async def test_view_names_are_escaped(make_client):
    client, _ = await make_client()
    html = await (await client.get("/")).text()
    assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt;" in html


async def test_unknown_view_image_is_404(make_client):
    client, _ = await make_client()
    assert (await client.get("/image/nope")).status == 404


async def test_only_the_ingress_proxy_may_open_it(make_client):
    client, _ = await make_client(allowed=("172.30.32.2",))
    assert (await client.get("/")).status == 403
    assert (await client.get("/image/home")).status == 403



async def test_preview_shows_portrait_upright(make_client):
    import io
    from PIL import Image
    client, _ = await make_client(orientation="portrait")
    img = await client.get("/image/home")
    assert Image.open(io.BytesIO(await img.read())).size == (1404, 1872)



async def settle():
    import asyncio
    for _ in range(5):
        await asyncio.sleep(0)


async def test_render_button_renders_one_view_and_returns_to_the_page(make_client):
    client, _ = await make_client()
    resp = await client.post("/render", data={"view": "home"}, allow_redirects=False)
    assert resp.status == 303 and resp.headers["Location"] == "./"
    await settle()
    assert client.rendered == ["home"]


async def test_render_all_button(make_client):
    client, _ = await make_client()
    await client.post("/render", data={}, allow_redirects=False)
    await settle()
    assert client.rendered == ["home", "<b>x</b>", "a?b"]


async def test_render_unknown_view_is_400(make_client):
    client, _ = await make_client()
    assert (await client.post("/render", data={"view": "nope"})).status == 400


async def test_background_renders_do_not_reload_the_page(make_client):
    client, _ = await make_client(stats={"home": {"rendered_at": 1.0, "seconds": 1.0, "error": None}})
    html = await (await client.get("/")).text()
    assert 'action="render"' in html and 'http-equiv="refresh"' not in html


async def test_page_reloads_only_until_a_requested_render_is_done(make_client):
    import time
    stats = {"home": {"rendered_at": 1.0, "seconds": 1.0, "error": None}}
    client, _ = await make_client(stats=stats)
    await client.post("/render", data={"view": "home"}, allow_redirects=False)
    html = await (await client.get("/")).text()
    assert 'http-equiv="refresh"' in html and "Rendering" in html
    stats["home"]["rendered_at"] = time.time() + 1          # the requested render finished
    html = await (await client.get("/")).text()
    assert 'http-equiv="refresh"' not in html and "Rendering" not in html


async def test_images_may_be_cached(make_client):
    client, _ = await make_client()
    resp = await client.get("/image/home")
    assert "no-store" not in resp.headers.get("Cache-Control", "")
    assert "max-age" in resp.headers.get("Cache-Control", "")


async def test_render_refused_outside_ingress(make_client):
    client, _ = await make_client(allowed=("172.30.32.2",))
    assert (await client.post("/render", data={})).status == 403



async def test_device_table_shows_what_the_device_was_shown(make_client):
    client, _ = await make_client()
    html = await (await client.get("/")).text()
    assert "<td>home</td>" in html


async def test_image_links_are_url_encoded(make_client):
    client, _ = await make_client()
    html = await (await client.get("/")).text()
    assert 'src="image/a%3Fb?' in html
    assert (await client.get("/image/a%3Fb")).status == 200


@pytest.mark.browser
@pytest.mark.parametrize("orientation", ["portrait", "landscape"])
async def test_preview_keeps_the_aspect_ratio(tmp_path, aiohttp_server, orientation):
    from playwright.async_api import async_playwright
    from app.imaging import layout_size, orient
    cache = ViewCache()
    w, h = layout_size(orientation)
    cache.put("home", encode_for_device(orient(text_screen("x", w, h), orientation)))
    server = await aiohttp_server(create_preview_app(
        DeviceStore(str(tmp_path / "d.json")), cache, lambda: ["home"], lambda: {},
        allowed_ips=("127.0.0.1",), orientation=orientation))
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 1400, "height": 900})
        await page.goto(str(server.make_url("/")))
        nw, nh, cw, ch = await page.eval_on_selector(
            ".view img", "e => [e.naturalWidth, e.naturalHeight, e.clientWidth, e.clientHeight]")
        await browser.close()
    assert abs(cw / ch - nw / nh) < 0.02
