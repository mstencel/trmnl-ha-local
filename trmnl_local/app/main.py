"""Add-on entrypoint: renderer in the background, device API on port 8099."""

import asyncio
import logging
import os
from datetime import datetime, timezone

import aiohttp
from aiohttp import web

from .cache import ViewCache
from .config import load_settings
from .entities import build_entities
from .ha import HaClient, HaError
from .protocol import create_app
from .renderer import Renderer
from .night import render_lead, rendering_paused
from .preview import create_preview_app
from .screen import resolve_screen
from .store import DeviceStore

log = logging.getLogger("trmnl_local")

PORT = 8099
PREVIEW_PORT = 8098  # ingress (HA's sidebar)


class EntityReposter:
    """Re-sends each device's last report, so its entities come back soon after HA restarts.
    Warns once while HA can't be reached, not every cycle."""

    def __init__(self, store: DeviceStore, ha) -> None:
        self.store, self.ha = store, ha
        self._failing = False

    async def run(self) -> None:
        try:
            for device in self.store.devices():
                if not device.headers or not device.last_request:
                    continue
                seen = datetime.fromtimestamp(device.last_request, timezone.utc).isoformat()
                for entity_id, value, attributes in build_entities(device.friendly_id, device.headers,
                                                                   seen):
                    await self.ha.set_state(entity_id, value, attributes)
        except Exception as err:
            if not self._failing:
                log.warning("Could not re-send the TRMNL entities (%s); will keep trying",
                            type(err).__name__)
            self._failing = True
            return
        if self._failing:
            log.info("Re-sending the TRMNL entities works again")
        self._failing = False


async def repost_entities(store: DeviceStore, ha) -> None:
    await EntityReposter(store, ha).run()


RENDER_EVENT = "trmnl_render"


async def handle_render_event(data: dict, views: list[str], render_view) -> None:
    """A trmnl_render event: re-render one view ({"view": ...}) or all of them."""
    view = data.get("view")
    if view is None:
        log.info("Rendering all views on request")
        for v in views:
            await render_view(v)
    elif view in views:
        log.info("Rendering %s on request", view)
        await render_view(view)
    else:
        log.warning("%s asked for view %r, which isn't one of %s", RENDER_EVENT, view, views)


async def listen_for_renders(ha, on_event, retry_seconds: float = 10) -> None:
    """Listens for trmnl_render events for as long as the add-on runs, reconnecting as needed."""
    while True:
        try:
            async for data in ha.listen(RENDER_EVENT):
                await on_event(data)
        except asyncio.CancelledError:
            raise
        except Exception as err:
            log.debug("Event listener disconnected (%s)", type(err).__name__)
        await asyncio.sleep(retry_seconds)


def render_list(views: list[str], night_view: str) -> list[str]:
    """The views to screenshot: the day views plus the night view."""
    return views + [night_view] if night_view and night_view not in views else list(views)


async def refresh_views(ha: HaClient, dashboard: str, views: list[str]) -> None:
    """Re-reads the dashboard's views into views; keeps the old list if HA can't be reached."""
    try:
        fresh = await ha.dashboard_views(dashboard)
    except HaError as err:  # its message names only the request and HA's error code, no token
        log.warning("Could not read dashboard %s: %s; keeping %s", dashboard, err, views)
        return
    except Exception as err:
        log.warning("Could not read dashboard %s (%s); keeping %s", dashboard, type(err).__name__, views)
        return
    if not fresh:
        log.warning("Dashboard %s has no views (is it an auto-generated dashboard?)", dashboard)
    if fresh != views:
        log.info("Dashboard %s views: %s", dashboard, fresh)
    views[:] = fresh


async def run() -> None:
    settings = load_settings()
    store = DeviceStore("/data/devices.json")
    cache = ViewCache()
    async with aiohttp.ClientSession() as session:
        ha = HaClient(session, os.environ["SUPERVISOR_TOKEN"])
        views: list[str] = list(settings.views)
        if views:
            log.info("Views from options: %s", views)

        reposter = EntityReposter(store, ha)

        async def before_cycle() -> None:
            if not settings.views:  # follow the dashboard's views as the owner edits it
                await refresh_views(ha, settings.dashboard, views)
            await reposter.run()

        def paused() -> bool:
            return rendering_paused(datetime.now().astimezone(), settings.night_start, settings.night_end,
                                    render_lead(settings.render_seconds))

        def screen():
            return resolve_screen(settings, store.devices())

        renderer = Renderer(settings, cache, screen=screen)
        await renderer.start()
        tasks = [asyncio.create_task(renderer.run_forever(
            lambda: render_list(views, settings.night_view), before_cycle, paused))]

        async def on_render_event(data: dict) -> None:
            await handle_render_event(data, render_list(views, settings.night_view), renderer.render_view)

        tasks.append(asyncio.create_task(listen_for_renders(ha, on_render_event)))

        runner = web.AppRunner(create_app(settings, store, cache, ha, lambda: list(views),
                                          render_now=renderer.render_view, screen=screen))
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", PORT).start()
        preview = web.AppRunner(create_preview_app(
            store, cache, lambda: render_list(views, settings.night_view), lambda: renderer.stats,
            orientation=settings.orientation, render=renderer.render_all))
        await preview.setup()
        await web.TCPSite(preview, "0.0.0.0", PREVIEW_PORT).start()
        log.info("TRMNL Local listening on port %d (pairing mode %s)", PORT,
                 "on" if settings.pairing_mode else "off")
        try:
            await asyncio.Event().wait()
        finally:
            for task in tasks:
                task.cancel()
            await runner.cleanup()
            await preview.cleanup()
            await renderer.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)  # access lines carry no secrets, but are noisy
    asyncio.run(run())


if __name__ == "__main__":
    main()
