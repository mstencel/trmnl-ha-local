import asyncio
import io

import pytest
from aiohttp import web
from PIL import Image

from app.cache import ViewCache
from app.config import Settings
from app.renderer import HEADER_PX, Renderer

pytestmark = pytest.mark.browser

# Like the HA frontend: <home-assistant>.hass.connected once the stored token is accepted. Draws a
# black box (size BOX CSS px) just below the header when logged in, a gray one when logged out.
PAGE = """<!doctype html><html><body style="margin:0;background:#fff">
<home-assistant></home-assistant>
<div id="box" style="position:absolute;left:0;top:HEADERpx;width:BOXpx;height:BOXpx"></div>
<div id="red" style="position:absolute;left:300px;top:HEADERpx;width:100px;height:100px;background:#f00"></div>
<script>
const t = JSON.parse(localStorage.getItem("hassTokens") || "{}");
const ok = t.access_token === "TOKEN";
document.querySelector("home-assistant").hass = {connected: ok};
document.getElementById("box").style.background = ok ? "#000" : "#888";  // gray = login form
</script></body></html>"""


@pytest.fixture
async def ha(aiohttp_server):
    state = {"token": "secret-token", "box": 100}

    async def page(request):
        html = (PAGE.replace("HEADER", str(HEADER_PX)).replace("BOX", str(state["box"]))
                .replace("TOKEN", state["token"]))
        return web.Response(text=html, content_type="text/html")
    app = web.Application()
    app.router.add_get("/d/{view}", page)
    server = await aiohttp_server(app)
    server.state = state
    return server


@pytest.fixture
async def renderer_for():
    made = []

    async def make(url, zoom=1.0, orientation="landscape", screen=None):
        r = Renderer(Settings(access_token="secret-token", dashboard="d", zoom=zoom,
                              orientation=orientation), ViewCache(),
                     ha_url=url, chromium_path=None, **({"screen": screen} if screen else {}))
        await r.start()
        made.append(r)
        return r
    yield make
    for r in made:
        await r.close()


def pixel(png, xy):
    return Image.open(io.BytesIO(png)).convert("L").getpixel(xy)


async def test_renders_view_into_cache_with_token(ha, renderer_for):
    r = await renderer_for(str(ha.make_url("")).rstrip("/"))
    await r.render_view("home")
    _, png = r.cache.latest("home")
    assert Image.open(io.BytesIO(png)).size == (1872, 1404)
    assert pixel(png, (50, 50)) == 0       # box drawn => token injected, header clipped off
    assert pixel(png, (500, 500)) == 255


async def test_failed_render_keeps_previous_image(ha, renderer_for):
    r = await renderer_for(str(ha.make_url("")).rstrip("/"))
    await r.render_view("home")
    before = r.cache.latest("home")
    await ha.close()
    await r.render_view("home")
    assert r.cache.latest("home") == before


async def test_failed_first_render_stores_text_screen(renderer_for):
    r = await renderer_for("http://127.0.0.1:9")
    await r.render_view("home")
    _, png = r.cache.latest("home")
    assert Image.open(io.BytesIO(png)).size == (1872, 1404)


async def test_render_all_continues_after_failure(ha, renderer_for):
    r = await renderer_for(str(ha.make_url("")).rstrip("/"))
    await r.render_all(["home", "energy"])
    assert r.cache.latest("home") and r.cache.latest("energy")


async def test_revoked_token_shows_login_error(ha, renderer_for):
    r = await renderer_for(str(ha.make_url("")).rstrip("/"))
    await r.render_view("home")
    good = r.cache.latest("home")
    ha.state["token"] = "rotated"  # HA no longer accepts the add-on's token
    await r.render_view("home")
    latest = r.cache.latest("home")
    assert latest != good
    assert pixel(latest[1], (50, 50)) == 255  # not a screenshot of the (logged-out) page


async def test_relaunches_after_browser_crash(ha, renderer_for):
    r = await renderer_for(str(ha.make_url("")).rstrip("/"))
    await r.render_view("home")
    await r._browser.close()  # Chromium died, e.g. out of memory
    ha.state["box"] = 300
    await r.render_view("home")
    assert pixel(r.cache.latest("home")[1], (250, 250)) == 0


async def test_zoom_scales_the_page(ha, renderer_for):
    r = await renderer_for(str(ha.make_url("")).rstrip("/"), zoom=2.0)
    await r.render_view("home")
    _, png = r.cache.latest("home")
    assert Image.open(io.BytesIO(png)).size == (1872, 1404)
    assert pixel(png, (150, 150)) == 0   # the 100 CSS px box is 200 px at zoom 2
    assert pixel(png, (250, 250)) == 255


async def test_logs_each_rendered_view(ha, renderer_for, caplog):
    caplog.set_level("INFO")
    r = await renderer_for(str(ha.make_url("")).rstrip("/"))
    await r.render_view("home")
    assert "Rendered /d/home" in caplog.text



async def test_records_render_stats(ha, renderer_for):
    r = await renderer_for(str(ha.make_url("")).rstrip("/"))
    await r.render_view("home")
    assert r.stats["home"]["error"] is None and r.stats["home"]["seconds"] > 0
    await ha.close()
    await r.render_view("home")
    assert r.stats["home"]["error"]


async def test_concurrent_renders_take_turns(ha, renderer_for):
    r = await renderer_for(str(ha.make_url("")).rstrip("/"))
    await asyncio.gather(r.render_view("home"), r.render_view("energy"))
    assert r.stats["home"]["error"] is None and r.stats["energy"]["error"] is None



async def test_portrait_is_laid_out_tall_and_turned_for_the_device(ha, renderer_for):
    r = await renderer_for(str(ha.make_url("")).rstrip("/"), orientation="portrait")
    await r.render_view("home")
    png = Image.open(io.BytesIO(r.cache.latest("home")[1])).convert("L")
    assert png.size == (1872, 1404)
    assert png.getpixel((50, 1404 - 50)) == 0     # the layout's top-left box, turned
    assert png.getpixel((50, 50)) == 255



async def test_pending_while_waiting_and_cleared_after(ha, renderer_for):
    r = await renderer_for(str(ha.make_url("")).rstrip("/"))
    first = asyncio.create_task(r.render_view("home"))
    await asyncio.sleep(0.05)
    second = asyncio.create_task(r.render_view("energy"))
    await asyncio.sleep(0.05)
    assert "energy" in r.pending
    await asyncio.gather(first, second)
    assert r.pending == set()



async def test_renders_for_the_og_with_automatic_zoom(ha, renderer_for):
    from app.screen import PRESETS
    r = await renderer_for(str(ha.make_url("")).rstrip("/"), zoom=0.0, screen=lambda: PRESETS["og"])
    await r.render_view("home")
    png = Image.open(io.BytesIO(r.cache.latest("home")[1])).convert("L")
    assert png.size == (800, 480)
    assert png.getpixel((50, 50)) == 0 and png.getpixel((150, 150)) == 255   # zoom 1: 100 px box


async def test_bwry_keeps_the_dashboards_red(ha, renderer_for):
    from app.screen import PRESETS
    r = await renderer_for(str(ha.make_url("")).rstrip("/"), screen=lambda: PRESETS["bwry"])
    await r.render_view("home")
    png = Image.open(io.BytesIO(r.cache.latest("home")[1])).convert("RGB")
    assert png.getpixel((350, 50)) == (255, 0, 0)


async def test_follows_a_screen_change(ha, renderer_for):
    from app.screen import PRESETS
    current = [PRESETS["x"]]
    r = await renderer_for(str(ha.make_url("")).rstrip("/"), screen=lambda: current[0])
    await r.render_view("home")
    current[0] = PRESETS["og"]
    await r.render_view("home")
    assert Image.open(io.BytesIO(r.cache.latest("home")[1])).size == (800, 480)
