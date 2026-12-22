"""Add-on entrypoint: renderer in the background, device API on port 8099."""

import asyncio
import logging
import os

import aiohttp
from aiohttp import web

from .cache import ViewCache
from .config import load_settings
from .ha import HaClient, HaError
from .protocol import create_app
from .renderer import Renderer
from .store import DeviceStore

log = logging.getLogger("trmnl_local")

PORT = 8099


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
        before_cycle = None
        if views:
            log.info("Views from options: %s", views)
        else:
            async def before_cycle() -> None:  # follow the dashboard's views as the owner edits it
                await refresh_views(ha, settings.dashboard, views)

        renderer = Renderer(settings, cache)
        await renderer.start()
        tasks = [asyncio.create_task(renderer.run_forever(
            lambda: render_list(views, settings.night_view), before_cycle))]

        runner = web.AppRunner(create_app(settings, store, cache, ha, lambda: list(views)))
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", PORT).start()
        log.info("TRMNL Local listening on port %d (pairing mode %s)", PORT,
                 "on" if settings.pairing_mode else "off")
        try:
            await asyncio.Event().wait()
        finally:
            for task in tasks:
                task.cancel()
            await runner.cleanup()
            await renderer.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)  # access lines carry no secrets, but are noisy
    asyncio.run(run())


if __name__ == "__main__":
    main()
