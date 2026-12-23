"""The TRMNL device API: /api/setup, /api/display, /api/log and image downloads.

Never answer with "status": 500 or "reset_firmware": true: the firmware wipes its Wi-Fi and
pairing on either (resetDeviceCredentials in the firmware's src/setup_session.cpp).
"""

import asyncio
import logging
import math
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from aiohttp import web

from .cache import ViewCache
from .config import Settings
from .entities import build_entities, is_charging, report
from .imaging import annotate, status_png
from .navigation import TAP_SOURCES, choose_view, tap_direction
from .night import night_until
from .screen import DEFAULT, Screen, screen_from_report
from .store import Device, DeviceStore

log = logging.getLogger(__name__)

STATUS_VIEW = "__status__"
ANNOTATED_VIEW = "__annotated__"
MIN_NIGHT_SLEEP = 60
MAX_REFRESH_MINUTES = 1440
# The device gives up on a request after 15 s and retries; every answer must come well before that
HELPER_TIMEOUT = 2.0
RENDER_WAIT = 8.0
LOG_LIMIT = 4096


def create_app(settings: Settings, store: DeviceStore, cache: ViewCache, ha,
               views: Callable[[], list[str]], clock: Callable[[], float] = time.time,
               local_time: Callable[[float], datetime] = lambda t: datetime.fromtimestamp(t).astimezone(),
               render_now: Callable[[str], Awaitable[None]] | None = None,
               screen: Callable[[], Screen] = lambda: DEFAULT) -> web.Application:
    state = {"pairing_mode": settings.pairing_mode, "screen": screen()}
    warned: set[tuple] = set()  # (device, reported screen) mismatches already logged
    background: set[asyncio.Task] = set()

    def spawn(coro) -> None:
        task = asyncio.create_task(coro)
        background.add(task)
        task.add_done_callback(background.discard)

    def authenticated(request: web.Request) -> Device:
        device = store.authenticate(request.headers.get("ID"), request.headers.get("Access-Token"))
        if device is None:
            raise web.HTTPUnauthorized()
        return device

    async def end_pairing(device: Device) -> None:
        state["pairing_mode"] = False
        log.info("Paired %s as %s", device.mac, device.friendly_id)
        try:
            await ha.set_pairing_mode(False)
            await ha.notify("TRMNL paired", f"TRMNL {device.mac} paired")
        except Exception:
            log.exception("Could not update the add-on options or notify Home Assistant")

    async def setup(request: web.Request) -> web.Response:
        mac = request.headers.get("ID")
        if not state["pairing_mode"] or not mac:
            log.info("Refused /api/setup from %s: pairing mode is off", mac)
            return web.json_response({
                "status": 404,
                "message": "Pairing is off. Turn on pairing_mode in the TRMNL Local add-on."})
        device = store.pair(mac)
        await end_pairing(device)
        return web.json_response({"status": 200, "api_key": device.api_key,
                                  "friendly_id": device.friendly_id, "image_url": "",
                                  "message": "Paired"})

    async def push_entities(device: Device, headers: dict[str, str], now: float) -> None:
        now_iso = datetime.fromtimestamp(now, timezone.utc).isoformat()  # = what the re-send uses
        try:
            for entity_id, value, attributes in build_entities(device.friendly_id, headers, now_iso):
                await ha.set_state(entity_id, value, attributes)
        except Exception:
            log.exception("Could not update the TRMNL entities in Home Assistant")

    async def helper_state(entity_id: str) -> str | None:
        if not entity_id:
            return None
        try:
            return await asyncio.wait_for(ha.get_state(entity_id), HELPER_TIMEOUT)
        except Exception as err:
            log.warning("Could not read %s (%s)", entity_id, type(err).__name__)
            return None

    async def fire_tap(device: Device, direction: str, view: str | None) -> None:
        try:
            await ha.fire_event("trmnl_tap", {"device": device.friendly_id, "direction": direction,
                                              "view": view})
        except Exception:
            log.exception("Could not fire the trmnl_tap event")

    def status_image() -> str:
        current = screen()
        key = f"{STATUS_VIEW}{current.width}x{current.height}{current.palette}"
        latest = cache.latest(key)
        if latest:
            return latest[0]
        return cache.put(key, status_png("Waiting for Home Assistant…", settings.orientation, current))

    async def render_views(names: list[str]) -> None:
        for name in names:
            await render_now(name)

    def check_screen(device: Device) -> None:
        """Re-renders when the screen to render for changed (auto mode), and says so when a fixed
        screen doesn't match what the device reports."""
        current = screen()
        if current != state["screen"]:
            state["screen"] = current
            log.info("Now rendering for a %d×%d %s screen", current.width, current.height, current.palette)
            if render_now:
                spawn(render_views([v for v in views()] + (
                    [settings.night_view] if settings.night_view and settings.night_view not in views() else [])))
        reported = screen_from_report(device.headers)
        if (settings.screen != "auto" and reported
                and (reported.width, reported.height) != (current.width, current.height)
                and (device.mac, reported) not in warned):
            warned.add((device.mac, reported))
            log.warning("Device %s reports an %d×%d screen, but the add-on renders %d×%d "
                        "(option screen: %s). Set screen to auto or match it.", device.friendly_id,
                        reported.width, reported.height, current.width, current.height, settings.screen)

    async def display(request: web.Request) -> web.Response:
        mac, token = request.headers.get("ID"), request.headers.get("Access-Token")
        if store.authenticate(mac, token) is None and state["pairing_mode"] and mac and token:
            # A device that already has a key (add-on reinstalled, HA restored) joins in the same
            # pairing window /api/setup uses, without going through the device's setup portal
            await end_pairing(store.adopt(mac, token))
        device = authenticated(request)
        now = clock()
        special_function = request.headers.get("special_function")
        update_source = request.headers.get("Update-Source")
        names = [v for v in views() if v != settings.night_view]  # the night view is for nights only
        local_now = local_time(now)
        night_end = night_until(local_now, settings.night_start, settings.night_end)
        tapped = special_function == "rewind" or update_source in TAP_SOURCES
        charging = is_charging(request.headers)
        refresh_minutes = (settings.refresh_minutes_charging
                           if charging and settings.refresh_minutes_charging > 0
                           else settings.refresh_minutes)
        helper_refresh, picked = await asyncio.gather(
            helper_state(settings.refresh_entity), helper_state(settings.view_entity))
        try:  # a helper entity can set the daytime refresh; 0 or not a number = not set
            helper_minutes = float(helper_refresh)
            if math.isfinite(helper_minutes) and helper_minutes > 0:
                refresh_minutes = min(MAX_REFRESH_MINUTES, max(1, round(helper_minutes)))
        except (TypeError, ValueError):
            pass
        other_function = special_function not in (None, "rewind")  # e.g. Identify from the menu
        direction = (None if other_function else
                     tap_direction(device, update_source, special_function, now, refresh_minutes))
        if night_end and update_source in TAP_SOURCES and direction is None:
            direction = "next"  # a tap after hours asleep shows fresh values of the current view

        if (night_end and not tapped) or other_function:
            index = device.view_index % len(names) if names else 0
        else:
            index = choose_view(device, len(names), update_source, special_function, now,
                                refresh_minutes, settings.rotate_minutes)
        if index != device.view_index or device.view_since == 0:
            device.view_since = now
        device.view_index = index
        device.last_request = now
        device.headers = report(request.headers)
        device.refresh_seconds = refresh_minutes * 60
        store.save(device)
        check_screen(device)

        shown = names[index] if names else None
        if night_end and not tapped and settings.night_view:
            shown = settings.night_view
        if picked and (picked in names or picked == settings.night_view):
            shown = picked  # picked by a Home Assistant helper
        device.shown = shown or ""
        store.save(device)
        if night_end and tapped and shown and render_now:
            # Nothing is rendered at night: take a fresh one for the tap, but don't keep the device
            # waiting; if it takes too long, the cached image goes now and the render finishes later
            task = asyncio.ensure_future(render_now(shown))
            background.add(task)
            task.add_done_callback(background.discard)
            try:
                await asyncio.wait_for(asyncio.shield(task), RENDER_WAIT)
            except asyncio.TimeoutError:
                log.info("Night render of %s is slow; sending the cached image", shown)
            except Exception:
                log.exception("Night render of %s failed", shown)
        latest = cache.latest(shown) if shown else None
        filename = latest[0] if latest else status_image()
        refresh_rate = refresh_minutes * 60

        notes = []
        if night_end:
            notes.append(f"Sleeping until {night_end:%H:%M} · updated {local_now:%H:%M}")
            refresh_rate = max(MIN_NIGHT_SLEEP, int((night_end - local_now).total_seconds()))
        percent = request.headers.get("Percent-Charged", "")
        if (settings.low_battery_percent > 0 and not charging and percent.isdigit()
                and int(percent) <= settings.low_battery_percent):
            notes.append(f"Battery {percent} % — please charge")
        corner = f"Updated {local_now:%H:%M}" if settings.show_updated and not night_end else None
        if notes or corner:
            footer = " · ".join(notes) or None
            filename = cache.put(ANNOTATED_VIEW,
                                 annotate(cache.by_filename(filename), footer=footer, corner=corner,
                                          orientation=settings.orientation,
                                          corner_position=settings.updated_position, screen=screen()))

        body = {
            "status": 0,
            "image_url": f"http://{request.host}/images/{filename}",
            "filename": filename,
            "refresh_rate": refresh_rate,
            "update_firmware": False,
            "reset_firmware": False,
            "special_function": "none",
        }
        if special_function == "rewind":
            body["action"] = "guest_mode"
        spawn(push_entities(device, dict(request.headers), now))
        if direction:
            spawn(fire_tap(device, direction, shown))
        return web.json_response(body)

    async def image(request: web.Request) -> web.Response:
        authenticated(request)
        png = cache.by_filename(request.match_info["filename"])
        if png is None:
            raise web.HTTPNotFound()
        return web.Response(body=png, content_type="image/png")

    async def device_log(request: web.Request) -> web.Response:
        device = authenticated(request)
        text = await request.text()
        log.info("Device %s log: %s", device.friendly_id, text[:LOG_LIMIT])
        return web.json_response({})

    app = web.Application()
    app.router.add_get("/api/setup", setup)
    app.router.add_get("/api/display", display)
    app.router.add_get("/images/{filename}", image)
    app.router.add_post("/api/log", device_log)
    return app
