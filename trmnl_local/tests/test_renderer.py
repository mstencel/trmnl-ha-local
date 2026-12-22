import io

import pytest
from aiohttp import web
from PIL import Image

from app.cache import ViewCache
from app.config import Settings
from app.renderer import HEADER_PX, Renderer

pytestmark = pytest.mark.browser

# Draws a black box just below the header, but only if the renderer logged in with the token
PAGE = f"""<!doctype html><html><body style="margin:0;background:#fff">
<div id="box" style="position:absolute;left:0;top:{HEADER_PX}px;width:100px;height:100px"></div>
<script>
const t = JSON.parse(localStorage.getItem("hassTokens") || "{{}}");
if (t.access_token === "secret-token") document.getElementById("box").style.background = "#000";
</script></body></html>"""


@pytest.fixture
async def ha(aiohttp_server):
    async def page(request):
        return web.Response(text=PAGE, content_type="text/html")
    app = web.Application()
    app.router.add_get("/d/{view}", page)
    return await aiohttp_server(app)


@pytest.fixture
async def renderer_for():
    made = []

    async def make(url):
        r = Renderer(Settings(access_token="secret-token", dashboard="d"), ViewCache(),
                     ha_url=url, chromium_path=None)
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
