"""The preview page in Home Assistant's sidebar (ingress): what each view looks like on the device."""

import html
from collections.abc import Callable
from datetime import datetime

from aiohttp import web

from .cache import ViewCache
from .store import DeviceStore

INGRESS_PROXY = "172.30.32.2"  # the only client ingress traffic comes from

STYLE = """
body{font-family:system-ui,sans-serif;margin:24px;color:#222;background:#f4f4f4}
h1{font-size:22px}h2{font-size:17px;margin:0 0 6px}
.view{background:#fff;border-radius:8px;padding:16px;margin:0 0 20px;max-width:960px}
.view img{width:100%;border:1px solid #ccc;image-rendering:pixelated}
.meta{color:#666;font-size:13px;margin:0 0 8px}.error{color:#b00020}
table{border-collapse:collapse;background:#fff}td,th{padding:6px 12px;border-bottom:1px solid #ddd;text-align:left}
"""


def _time(epoch: float | None) -> str:
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M:%S") if epoch else "never"


def create_preview_app(store: DeviceStore, cache: ViewCache, views: Callable[[], list[str]],
                       stats: Callable[[], dict], allowed_ips: tuple[str, ...] = (INGRESS_PROXY,)
                       ) -> web.Application:
    @web.middleware
    async def only_ingress(request: web.Request, handler):
        if request.remote not in allowed_ips:
            raise web.HTTPForbidden()
        return await handler(request)

    async def page(request: web.Request) -> web.Response:
        parts = [f"<!doctype html><meta charset=utf-8><title>TRMNL Local</title><style>{STYLE}</style>",
                 "<h1>TRMNL Local — what the device gets</h1>"]
        for view in views():
            name = html.escape(view)
            info = stats().get(view, {})
            latest = cache.latest(view)
            meta = (f"Rendered {_time(info.get('rendered_at'))} ({info.get('seconds', 0):.1f} s)"
                    if info else "Not rendered yet")
            if latest:
                meta += f" · {len(latest[1]) // 1024} KB · {html.escape(latest[0])}"
            parts.append(f"<div class=view><h2>{name}</h2><p class=meta>{meta}</p>")
            if info.get("error"):
                parts.append(f"<p class=error>Last render failed: {html.escape(info['error'])}</p>")
            if latest:
                parts.append(f'<img src="image/{html.escape(view, quote=True)}?{latest[0]}" alt="{name}">')
            parts.append("</div>")
        parts.append("<h2>Devices</h2><table><tr><th>Device</th><th>Last seen</th><th>View</th>"
                     "<th>Battery</th></tr>")
        names = views()
        for d in store.devices():
            view = names[d.view_index % len(names)] if names else "—"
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
        return web.Response(body=latest[1], content_type="image/png",
                            headers={"Cache-Control": "no-store"})

    app = web.Application(middlewares=[only_ingress])
    app.router.add_get("/", page)
    app.router.add_get("/image/{view}", image)
    return app
