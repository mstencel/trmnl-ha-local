"""Screenshots dashboard views with one headless Chromium page, into the ViewCache."""

import asyncio
import io
import json
import logging
from collections.abc import Callable

from PIL import Image
from playwright.async_api import Browser, Page, Playwright, async_playwright

from .cache import ViewCache
from .config import Settings
from .imaging import HEIGHT, WIDTH, encode_for_device, text_screen

log = logging.getLogger(__name__)

HEADER_PX = 56  # HA toolbar height clipped off the top; verify against the real HA (plan Task 10)
SETTLE_SECONDS = 1.5
NAVIGATION_TIMEOUT_MS = 30_000


class Renderer:
    def __init__(self, settings: Settings, cache: ViewCache,
                 ha_url: str = "http://homeassistant:8123",
                 chromium_path: str | None = "/usr/bin/chromium") -> None:
        self.settings = settings
        self.cache = cache
        self.ha_url = ha_url
        self.chromium_path = chromium_path
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._page: Page | None = None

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
        self._browser = await self._playwright.chromium.launch(
            executable_path=self.chromium_path, args=["--no-sandbox", "--disable-dev-shm-usage"])
        self._page = await self._browser.new_page(
            viewport={"width": WIDTH, "height": HEIGHT + HEADER_PX})
        await self._page.add_init_script(self._login_script())

    async def render_view(self, view: str) -> None:
        url = f"{self.ha_url}/{self.settings.dashboard}/{view}"
        try:
            await self._page.goto(url, wait_until="networkidle", timeout=NAVIGATION_TIMEOUT_MS)
            await asyncio.sleep(SETTLE_SECONDS)
            shot = await self._page.screenshot(
                clip={"x": 0, "y": HEADER_PX, "width": WIDTH, "height": HEIGHT})
            self.cache.put(view, encode_for_device(Image.open(io.BytesIO(shot))))
        except Exception as err:  # never log the token: the message holds only the URL and error
            log.warning("Rendering %s failed: %s", url, type(err).__name__)
            if self.cache.latest(view) is None:
                self.cache.put(view, encode_for_device(text_screen("Can't reach Home Assistant")))

    async def render_all(self, views: list[str]) -> None:
        for view in views:
            await self.render_view(view)

    async def run_forever(self, views: Callable[[], list[str]]) -> None:
        while True:
            await self.render_all(views())
            await asyncio.sleep(self.settings.render_seconds)

    async def close(self) -> None:
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
