"""Screenshots dashboard views with one headless Chromium page, into the ViewCache."""

import asyncio
import io
import json
import logging
import time
from collections.abc import Awaitable, Callable

from PIL import Image
from playwright.async_api import Browser, Page, Playwright, async_playwright

from .cache import ViewCache
from .config import Settings
from .imaging import encode_for_device, layout_size, orient, status_png
from .screen import DEFAULT, Screen, auto_zoom

log = logging.getLogger(__name__)

HEADER_PX = 56  # HA toolbar height clipped off the top; verify against the real HA (plan Task 10)
NAVIGATION_TIMEOUT_MS = 30_000
LOGIN_TIMEOUT_MS = 20_000
LOGIN_FAILED = "Home Assistant login failed. Check the add-on's access_token."
UNREACHABLE = "Can't reach Home Assistant"


class LoginFailed(Exception):
    pass


class Renderer:
    def __init__(self, settings: Settings, cache: ViewCache,
                 ha_url: str = "http://homeassistant:8123",
                 chromium_path: str | None = "/usr/bin/chromium",
                 screen: Callable[[], Screen] = lambda: DEFAULT) -> None:
        self.settings = settings
        self.cache = cache
        self.ha_url = ha_url
        self.chromium_path = chromium_path
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._page: Page | None = None
        self.screen = screen  # which screen to render for; may change when another device pairs
        self._shape: tuple | None = None  # (width, height, zoom) the page is set up for
        self._lock = asyncio.Lock()  # one page: renders take turns
        self.pending: set[str] = set()  # views waiting for or being rendered (for the preview page)
        self.stats: dict[str, dict] = {}  # view -> rendered_at, seconds, error (for the preview page)

    def _login_script(self) -> str:
        tokens = {
            "access_token": self.settings.access_token, "token_type": "Bearer",
            "expires_in": 1800, "hassUrl": self.ha_url, "clientId": self.ha_url + "/",
            "expires": 9999999999999, "refresh_token": "",
        }
        items = {
            "hassTokens": json.dumps(tokens),
            "dockedSidebar": json.dumps("always_hidden"),
            "selectedTheme": json.dumps({"theme": self.settings.theme or "default",
                                         "dark": self.settings.dark_mode}),
        }
        return "".join(f"localStorage.setItem({json.dumps(k)}, {json.dumps(v)});"
                       for k, v in items.items())

    async def start(self) -> None:
        self._playwright = await async_playwright().start()
        await self._launch()

    async def _launch(self) -> None:
        self._browser = await self._playwright.chromium.launch(
            executable_path=self.chromium_path, args=["--no-sandbox", "--disable-dev-shm-usage"])
        self._page, self._shape = None, None

    def _current_shape(self) -> tuple[int, int, float, Screen]:
        screen = self.screen()
        width, height = layout_size(self.settings.orientation, screen)  # as it hangs on the wall
        return width, height, self.settings.zoom or auto_zoom(screen), screen

    async def _ensure_browser(self) -> Screen:
        """A live browser with a page sized for the current screen; returns that screen."""
        if self._browser is None or not self._browser.is_connected():
            if self._browser is not None:
                log.warning("Chromium is gone; relaunching it")
                try:
                    await self._browser.close()
                except Exception:
                    pass
            await self._launch()
        width, height, zoom, screen = self._current_shape()
        if self._page is None or self._page.is_closed() or self._shape != (width, height, zoom):
            if self._page is not None and not self._page.is_closed():
                await self._page.close()
            self._page = await self._browser.new_page(
                viewport={"width": round(width / zoom), "height": round(height / zoom) + HEADER_PX},
                device_scale_factor=zoom)
            await self._page.add_init_script(self._login_script())
            self._shape = (width, height, zoom)
            log.info("Rendering for a %d×%d %s screen at zoom %g", screen.width, screen.height,
                     screen.palette, zoom)
        return screen

    async def render_view(self, view: str) -> None:
        self.pending.add(view)
        try:
            async with self._lock:
                started = time.monotonic()
                error = await self._render(view)
                self.stats[view] = {"rendered_at": time.time(), "seconds": time.monotonic() - started,
                                    "error": error}
        finally:
            self.pending.discard(view)

    async def _render(self, view: str) -> str | None:
        """Renders one view into the cache; returns what went wrong, or None."""
        path = f"/{self.settings.dashboard}/{view}"
        log.info("Rendering %s", path)
        url = self.ha_url + path
        try:
            screen = await self._ensure_browser()
            width, height, zoom = self._shape
            await self._page.goto(url, wait_until="networkidle", timeout=NAVIGATION_TIMEOUT_MS)
            try:  # the frontend connects only if HA accepted the token
                await self._page.wait_for_function(
                    "() => document.querySelector('home-assistant')?.hass?.connected === true",
                    timeout=LOGIN_TIMEOUT_MS)
            except Exception as err:
                raise LoginFailed() from err
            if not self._page.url.split("?")[0].endswith(path):  # sent to the login page
                raise LoginFailed()
            await asyncio.sleep(self.settings.settle_seconds)
            shot = await self._page.screenshot(clip={
                "x": 0, "y": HEADER_PX, "width": round(width / zoom), "height": round(height / zoom)})
            layout = Image.open(io.BytesIO(shot)).convert("RGB")
            if layout.size != (width, height):
                layout = layout.resize((width, height), Image.Resampling.LANCZOS)
            png = encode_for_device(orient(layout, self.settings.orientation), screen)
            self.cache.put(view, png)
            log.info("Rendered %s (%d KB)", path, len(png) // 1024)
            return None
        except LoginFailed:
            log.warning("Rendering %s failed: Home Assistant did not accept the access token", url)
            self.cache.put(view, status_png(LOGIN_FAILED, self.settings.orientation, self.screen()))
            return "Home Assistant did not accept the access token"
        except Exception as err:  # never log the token: the message holds only the URL and error
            log.warning("Rendering %s failed: %s", url, type(err).__name__)
            if self.cache.latest(view) is None:
                self.cache.put(view, status_png(UNREACHABLE, self.settings.orientation, self.screen()))
            return type(err).__name__

    async def render_all(self, views: list[str]) -> None:
        for view in views:
            await self.render_view(view)

    async def run_forever(self, views: Callable[[], list[str]],
                          before_cycle: Callable[[], Awaitable[None]] | None = None,
                          paused: Callable[[], bool] | None = None) -> None:
        while True:
            try:
                if before_cycle:
                    await before_cycle()
                if not (paused and paused()):  # e.g. at night, when the device sleeps anyway
                    await self.render_all(views())
            except Exception:
                log.exception("Render cycle failed")
            await asyncio.sleep(self.settings.render_seconds)

    async def close(self) -> None:
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
