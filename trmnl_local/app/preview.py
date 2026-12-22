"""The preview page in Home Assistant's sidebar (ingress): what each view looks like on the device."""

import asyncio
import html
import io
import logging
import time
from collections.abc import Awaitable, Callable
from urllib.parse import quote
from datetime import datetime

from aiohttp import web

from PIL import Image

from .cache import ViewCache
from .imaging import upright
from .store import DeviceStore

log = logging.getLogger(__name__)

INGRESS_PROXY = "172.30.32.2"  # the only client ingress traffic comes from

STYLE = """
body{font-family:system-ui,sans-serif;margin:24px;color:#222;background:#f4f4f4}
h1{font-size:22px}h2{font-size:17px;margin:0 0 6px}
.view{background:#fff;border-radius:8px;padding:16px;margin:0 0 20px;max-width:960px}
.view img{display:block;border:1px solid #ccc;width:auto;height:auto;max-width:100%;max-height:85vh;
object-fit:contain}
.meta{color:#666;font-size:13px;margin:0 0 8px}.error{color:#b00020}
form{display:inline}button{font:inherit;padding:4px 12px;margin:0 0 8px;cursor:pointer}
.busy{color:#8a5a00}
table{border-collapse:collapse;background:#fff}td,th{padding:6px 12px;border-bottom:1px solid #ddd;text-align:left}
"""


def _time(epoch: float | None) -> str:
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M:%S") if epoch else "never"


def create_preview_app(store: DeviceStore, cache: ViewCache, views: Callable[[], list[str]],
                       stats: Callable[[], dict], allowed_ips: tuple[str, ...] = (INGRESS_PROXY,),
                       orientation: str = "landscape",
                       render: Callable[[list[str]], Awaitable[None]] | None = None
                       ) -> web.Application:
    background: set[asyncio.Task] = set()
    requested: dict[str, float] = {}  # views the user asked to render -> when (the page waits for them)

    def waiting() -> set[str]:
        current = stats()
        for view, at in list(requested.items()):
            if current.get(view, {}).get("rendered_at", 0) >= at:
                del requested[view]
        return set(requested)

    def button(label: str, view: str | None = None) -> str:
        if render is None:
            return ""
        field = f'<input type=hidden name=view value="{html.escape(view, quote=True)}">' if view is not None else ""
        return f'<form method=post action="render">{field}<button>{label}</button></form>'

    @web.middleware
    async def only_ingress(request: web.Request, handler):
        if request.remote not in allowed_ips:
            raise web.HTTPForbidden()
        return await handler(request)

    async def page(request: web.Request) -> web.Response:
        busy = waiting()  # only renders asked for here reload the page; background ones don't
        refresh = '<meta http-equiv="refresh" content="3">' if busy else ""
        parts = [f"<!doctype html><meta charset=utf-8>{refresh}<title>TRMNL Local</title><style>{STYLE}</style>",
                 "<h1>TRMNL Local — what the device gets</h1>", button("Render all now"),
                 "<p class=meta>New images reach the device at its next wake or tap.</p>"]
        for view in views():
            name = html.escape(view)
            info = stats().get(view, {})
            latest = cache.latest(view)
            meta = (f"Rendered {_time(info.get('rendered_at'))} ({info.get('seconds', 0):.1f} s)"
                    if info else "Not rendered yet")
            if latest:
                meta += f" · {len(latest[1]) // 1024} KB · {html.escape(latest[0])}"
            parts.append(f"<div class=view><h2>{name}</h2><p class=meta>{meta}</p>")
            parts.append("<p class=busy>Rendering…</p>" if view in busy else button("Render now", view))
            if info.get("error"):
                parts.append(f"<p class=error>Last render failed: {html.escape(info['error'])}</p>")
            if latest:
                parts.append(f'<img src="image/{quote(view, safe="")}?{latest[0]}" alt="{name}">')
            parts.append("</div>")
        parts.append("<h2>Devices</h2><table><tr><th>Device</th><th>Last seen</th><th>View</th>"
                     "<th>Battery</th></tr>")
        for d in store.devices():
            view = d.shown or "—"
            battery = d.headers.get("Percent-Charged")
            parts.append(f"<tr><td>{html.escape(d.friendly_id)}</td><td>{_time(d.last_request)}</td>"
                         f"<td>{html.escape(view)}</td><td>{html.escape(battery) + ' %' if battery else '—'}"
                         "</td></tr>")
        parts.append("</table>")
        return web.Response(text="".join(parts), content_type="text/html")

    async def image(request: web.Request) -> web.Response:
        latest = cache.latest(request.match_info["view"])
        if latest is None:
            raise web.HTTPNotFound()
        png = latest[1]
        if orientation != "landscape":  # show it the way it hangs on the wall
            buf = io.BytesIO()
            upright(Image.open(io.BytesIO(png)), orientation).save(buf, "PNG")
            png = buf.getvalue()
        # The page links each image with its content hash, so a cached copy is never stale
        return web.Response(body=png, content_type="image/png",
                            headers={"Cache-Control": "private, max-age=86400"})

    async def render_request(request: web.Request) -> web.Response:
        if render is None:
            raise web.HTTPNotFound()
        form = await request.post()
        names = views()
        if "view" in form:
            if form["view"] not in names:
                raise web.HTTPBadRequest(text="Unknown view")
            names = [form["view"]]
        now = time.time()
        for name in names:
            requested[name] = now
        task = asyncio.create_task(render(names))  # the page shows progress; don't hold the request
        background.add(task)
        task.add_done_callback(background.discard)
        raise web.HTTPSeeOther(location="./")  # relative, so it stays under the ingress path

    app = web.Application(middlewares=[only_ingress])
    app.router.add_get("/", page)
    app.router.add_post("/render", render_request)
    app.router.add_get("/image/{view}", image)
    return app
