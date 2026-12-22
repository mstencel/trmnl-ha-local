# TRMNL Local (Home Assistant add-on) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Home Assistant add-on that serves TRMNL's device API on the LAN, so an unmodified TRMNL X shows screenshots of an HA dashboard, moves between its views with the touch bar, and reports its battery to HA as entities.

**Architecture:** One Python process in the add-on container. A background renderer (Playwright + system Chromium) logs in to the HA frontend with a long-lived token, screenshots every view of the configured dashboard on a schedule, converts each to a 4-bit grayscale PNG and stores it in an in-memory cache. An aiohttp server answers the device's `/api/setup`, `/api/display`, `/api/log` and image requests instantly from that cache, keeps per-device state in `/data/devices.json`, and pushes device sensors to HA through the Supervisor API.

**Tech Stack:** Python 3.11+, aiohttp, Playwright (Python) driving Debian's `chromium`, Pillow, numpy, pytest + pytest-aiohttp. Add-on base image `ghcr.io/home-assistant/{arch}-base-debian:bookworm`.

**Spec:** `docs/superpowers/specs/2026-12-22-trmnl-ha-local-design.md` (read it first). Firmware facts below come from `trmnl-firmware` at commit `10bcebb` (`/Users/miroslavstencel/src/others/trmnl-firmware`).

## Global Constraints

- No outbound internet traffic at runtime; the only hosts contacted are `http://supervisor` and `http://homeassistant:8123`.
- Listen on `0.0.0.0:8099`, plain HTTP.
- Target device TRMNL X: render size **1872×1404**; PNG **≤ 750,000 bytes**; **16 gray levels (4-bit)**.
- `filename` = first 16 hex chars of SHA-256 of the PNG bytes + `.png`.
- `refresh_rate` in responses = `refresh_minutes × 60`.
- `image_url` = `http://{request.host}/images/{filename}` (same origin as the device's Server URL, or the device won't send its key).
- `/api/setup` succeeds only while pairing mode is on; a success turns it off. Outside pairing mode it never returns a key, also not for a known MAC.
- Every endpoint except `/api/setup` requires a matching `ID` + `Access-Token` pair (constant-time compare); a mismatch gets HTTP 401 with no body.
- **Never** send `"status": 500` or `"reset_firmware": true`: the firmware answers both by wiping its Wi-Fi and pairing (`resetDeviceCredentials`, `src/setup_session.cpp:68`). Never send `update_firmware: true`.
- The HA long-lived token lives only in the add-on options; never log it.

## Firmware protocol reference (verified)

- Device → `/api/setup` headers: `ID` (MAC), `FW-Version`, `Model`, `Width`, `Height`, `RSSI`. Success body: `{"status":200,"api_key":…,"friendly_id":…,"image_url":"","message":…}`; any other `status` = failure.
- Device → `/api/display` headers: `ID`, `Access-Token`, `Update-Source`, `Refresh-Rate`, `Battery-Voltage`, `Battery-Charging` (`1`/`0`), `USB-Connected` (`true`/`false`), `Percent-Charged`, `RSSI`, `FW-Version`, `Model`, `Width`, `Height`, optional `special_function` (`rewind` on a left tap).
- `Update-Source` values (`lib/trmnl/src/logging_parsers.cpp`): `timer`; touch/button wakes are `button`, `EXT0`, `EXT1` or `touchpad`; `powercycle` after power-on.
- Right tap = plain request (no `special_function`). Closing the menu fetches nothing (`show_last_image()`). A middle-hold also fetches with no `special_function` (counts as a tap; accepted).
- `/api/display` success: `status` `0`. For a `rewind` request the device additionally requires `"action":"guest_mode"` with `image_url` and `filename` (`src/display_session.cpp` `case SF_REWIND`).
- Device caches by `filename`; same filename ⇒ no download, no redraw.

## Review Focus

1. **HA down, restarting, or token revoked** → the device gets a readable "Can't reach Home Assistant" screen (or the last good image), never an error loop or a wiped device. Tests: Task 7 `test_display_without_cached_image_serves_text_screen`, Task 8 `test_failed_render_keeps_previous_image`.
2. **Owner removes views from the dashboard** → stored view index beyond the new count wraps, no crash. Test: Task 3 `test_index_beyond_view_count_wraps`.
3. **Image replaced by a re-render between the display response and the download** → the previous image is still downloadable. Test: Task 5 `test_previous_image_still_served`.
4. **Device reset while pairing mode is off** → `/api/setup` refused, existing record untouched. Test: Task 7 `test_setup_refused_outside_pairing_keeps_record`.
5. **Power loss while writing device state** → `/data/devices.json` never left half-written; a missing file means no devices. Tests: Task 2 `test_save_is_atomic`, `test_missing_file_is_empty_store`.

---

## File Structure

```
trmnl-ha-local/
  repository.yaml                 # HA add-on repository manifest
  trmnl_local/                    # the add-on
    config.yaml  build.yaml  Dockerfile  requirements.txt  requirements-dev.txt  pytest.ini
    README.md                     # owner setup steps
    app/
      __init__.py
      config.py      # Settings, load_settings
      store.py       # Device, DeviceStore (persistence + auth)
      navigation.py  # choose_view: which view a request gets
      imaging.py     # encode_for_device, text_screen
      cache.py       # ViewCache
      entities.py    # build_entities: device headers -> HA states
      ha.py          # HaClient: Supervisor/HA REST + websocket
      protocol.py    # create_app: aiohttp routes for the device
      renderer.py    # Renderer: Playwright screenshots into ViewCache
      main.py        # wiring + entrypoint
    tests/
      test_config.py test_store.py test_navigation.py test_imaging.py test_cache.py
      test_entities.py test_ha.py test_protocol.py test_renderer.py
```

Run all commands from `trmnl_local/` inside a venv: `python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt -r requirements-dev.txt`.

---

### Task 1: Scaffold and settings

**Files:**
- Create: `repository.yaml`, `trmnl_local/requirements.txt`, `trmnl_local/requirements-dev.txt`, `trmnl_local/pytest.ini`, `trmnl_local/app/__init__.py`, `trmnl_local/app/config.py`, `.gitignore`
- Test: `trmnl_local/tests/test_config.py`

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True)
  class Settings:
      access_token: str
      dashboard: str
      views: list[str]          # [] = all views of the dashboard
      refresh_minutes: int = 5
      rotate_minutes: int = 0   # 0 = no automatic rotation
      pairing_mode: bool = True
      theme: str = ""
      dark_mode: bool = False
      render_seconds: int = 60
  def load_settings(path: str = "/data/options.json") -> Settings
  ```

- [ ] **Step 1:** `repository.yaml`: `name: TRMNL Local`, `url:` placeholder, `maintainer:` placeholder. `requirements.txt`: `aiohttp`, `playwright`, `pillow`, `numpy` (pin current versions). `requirements-dev.txt`: `pytest`, `pytest-aiohttp`. `pytest.ini`: `asyncio_mode = auto`, `markers = browser: needs Chromium (playwright install chromium)`. `.gitignore`: `.venv/`, `__pycache__/`, `.pytest_cache/`.
- [ ] **Step 2: Write the failing tests**
  ```python
  def test_loads_all_fields(tmp_path):
      p = tmp_path / "options.json"
      p.write_text(json.dumps({"access_token": "t", "dashboard": "trmnl", "views": ["home"],
          "refresh_minutes": 10, "rotate_minutes": 30, "pairing_mode": False,
          "theme": "eink", "dark_mode": True, "render_seconds": 120}))
      s = load_settings(str(p))
      assert s.views == ["home"] and s.refresh_minutes == 10 and s.pairing_mode is False

  def test_missing_optional_fields_use_defaults(tmp_path):
      p = tmp_path / "options.json"; p.write_text(json.dumps({"access_token": "t", "dashboard": "trmnl"}))
      s = load_settings(str(p))
      assert (s.views, s.refresh_minutes, s.rotate_minutes, s.pairing_mode, s.render_seconds) == ([], 5, 0, True, 60)
  ```
- [ ] **Step 3:** Run `pytest tests/test_config.py -v` → FAIL (import error).
- [ ] **Step 4:** Implement `Settings` and `load_settings` in `app/config.py`; unknown keys are ignored.
- [ ] **Step 5:** Run `pytest tests/test_config.py -v` → PASS.
- [ ] **Step 6:** Commit: `git add -A && git commit -m "Scaffold add-on and load its settings"`.

### Task 2: Device store

**Files:**
- Create: `trmnl_local/app/store.py`
- Test: `trmnl_local/tests/test_store.py`

**Interfaces:**
- Produces:
  ```python
  @dataclass
  class Device:
      mac: str
      api_key: str
      friendly_id: str          # 6 uppercase hex chars
      view_index: int = 0
      view_since: float = 0.0   # epoch s the current view was first shown
      last_request: float = 0.0 # epoch s of the last /api/display
  class DeviceStore:
      def __init__(self, path: str) -> None      # loads; missing file = empty
      def get(self, mac: str) -> Device | None
      def pair(self, mac: str) -> Device          # new record or replaces existing, new key; saves
      def authenticate(self, mac: str | None, token: str | None) -> Device | None
      def save(self, device: Device) -> None      # atomic write of the whole store
  ```

- [ ] **Step 1: Write the failing tests**
  - `test_pair_creates_device_with_random_key`: `pair("AA:BB")` → `len(api_key) >= 32`, `re.fullmatch(r"[0-9A-F]{6}", friendly_id)`; two pairs of different MACs have different keys.
  - `test_pair_again_replaces_key`: second `pair("AA:BB")` → new key; `authenticate("AA:BB", old_key) is None`.
  - `test_authenticate`: right key → the Device; wrong key, unknown MAC, `None` token → `None`.
  - `test_persists_across_instances`: pair, set `view_index=2`, `save`; new `DeviceStore(same path).get("AA:BB").view_index == 2`.
  - `test_missing_file_is_empty_store`: `DeviceStore(tmp_path/"none.json").get("AA:BB") is None`.
  - `test_save_is_atomic`: monkeypatch `os.replace` to raise after the temp file is written; the original file still parses as JSON with the old content.
- [ ] **Step 2:** Run `pytest tests/test_store.py -v` → FAIL.
- [ ] **Step 3:** Implement in `app/store.py`. Keys from `secrets.token_urlsafe(32)`, friendly id from `secrets.token_hex(3).upper()`, compare with `hmac.compare_digest`. Save: write `path + ".tmp"`, `flush` + `os.fsync`, then `os.replace`. MAC keys are compared upper-cased.
- [ ] **Step 4:** Run `pytest tests/test_store.py -v` → PASS.
- [ ] **Step 5:** Commit `"Store paired devices"`.

### Task 3: View navigation

**Files:**
- Create: `trmnl_local/app/navigation.py`
- Test: `trmnl_local/tests/test_navigation.py`

**Interfaces:**
- Consumes: `Device` (Task 2).
- Produces:
  ```python
  TAP_SOURCES = frozenset({"button", "EXT0", "EXT1", "touchpad"})
  def choose_view(device: Device, view_count: int, update_source: str | None,
                  special_function: str | None, now: float,
                  refresh_minutes: int, rotate_minutes: int) -> int   # new view index
  ```
  Pure; the caller updates `view_index`, `view_since` (when the index changed) and `last_request`.

Rules, in order: `view_count <= 0` → 0. Start from `device.view_index % view_count`. `special_function == "rewind"` → previous (wraps). `update_source in TAP_SOURCES` and (`device.last_request == 0` or `now - device.last_request < refresh_minutes*60`) → next (wraps). Otherwise (timer, `powercycle`, a tap-sourced refresh that fell due while awake): next if `rotate_minutes > 0` and `now - device.view_since >= rotate_minutes*60`, else same.

- [ ] **Step 1: Write the failing tests** (Device with `view_index=1`, `view_since=1000`, `last_request=1000`, 3 views, `refresh_minutes=5`):
  - `test_timer_keeps_view`: `("timer", None, now=1300, rotate=0)` → 1
  - `test_timer_rotates_when_due`: `("timer", None, now=1000+1800, rotate=30)` → 2
  - `test_timer_does_not_rotate_early`: `("timer", None, now=1000+1799, rotate=30)` → 1
  - `test_tap_moves_next`: `("button", None, now=1100)` → 2; `("EXT1", None, 1100)` → 2
  - `test_tap_wraps`: `view_index=2`, `("button", None, 1100)` → 0
  - `test_rewind_moves_back_and_wraps`: `("button", "rewind", 1100)` → 0; with `view_index=0` → 2
  - `test_refresh_due_while_awake_is_not_a_tap`: `("button", None, now=1000+300)` → 1
  - `test_powercycle_keeps_view`: `("powercycle", None, 1100)` → 1
  - `test_index_beyond_view_count_wraps`: `view_index=7`, 3 views, `("timer", None, 1100)` → 1
  - `test_no_views`: `view_count=0` → 0
- [ ] **Step 2:** Run `pytest tests/test_navigation.py -v` → FAIL.
- [ ] **Step 3:** Implement `choose_view` per the rules above.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `"Choose the view for each device request"`.

### Task 4: E-ink image encoding

**Files:**
- Create: `trmnl_local/app/imaging.py`
- Test: `trmnl_local/tests/test_imaging.py`

**Interfaces:**
- Produces:
  ```python
  WIDTH, HEIGHT = 1872, 1404
  MAX_PNG_BYTES = 750_000
  class ImageTooLarge(Exception): ...
  def encode_for_device(img: Image.Image, width: int = WIDTH, height: int = HEIGHT,
                        max_bytes: int = MAX_PNG_BYTES) -> bytes
  def text_screen(message: str, width: int = WIDTH, height: int = HEIGHT) -> Image.Image
  ```

`encode_for_device`: convert to `L`, resize to exactly `width×height` if different (LANCZOS), then try dither strategies in order `floyd` (Pillow `quantize` onto a 16-entry gray palette with `Dither.FLOYDSTEINBERG`), `ordered` (4×4 Bayer, below), `none` (quantize, no dither); return the first PNG ≤ `max_bytes`, else raise `ImageTooLarge`. Output: mode `P`, palette = 16 grays `0,17,…,255`, saved with `bits=4`, `optimize=True`.

Ordered dither (numpy): `bayer = np.array([[0,8,2,10],[12,4,14,6],[3,11,1,9],[15,7,13,5]]) / 16 - 0.5`; `level = clip(floor(gray/255*15 + 0.5 + tile(bayer)), 0, 15)`.

`text_screen`: white `L` image, message centered in black, Pillow default font at size ≈ 48 (`ImageFont.load_default(size=48)`).

- [ ] **Step 1: Write the failing tests**
  - `test_output_is_4bit_png_of_device_size`: RGB gradient 1872×1404 → bytes start with PNG signature; `png[24] == 4` (IHDR bit depth); `png[25] == 3` (indexed); `Image.open` size `(1872, 1404)`; `len(set(img.getdata())) <= 16`.
  - `test_resizes_other_sizes`: 1000×700 input → output size `(1872, 1404)`.
  - `test_falls_back_when_too_large`: random-noise image, `max_bytes=600_000` → returns bytes `<= 600_000` (any strategy).
  - `test_raises_when_nothing_fits`: noise image, `max_bytes=1000` → `ImageTooLarge`.
  - `test_flat_ui_fits_with_floyd`: white image with a few black rectangles and text → `len <= 750_000` (sanity check that dashboards fit with the first strategy).
  - `test_text_screen_size`: `text_screen("x").size == (1872, 1404)`.
- [ ] **Step 2:** Run `pytest tests/test_imaging.py -v` → FAIL.
- [ ] **Step 3:** Implement per above.
- [ ] **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `"Encode screenshots as 4-bit e-ink PNGs"`.

### Task 5: View cache

**Files:**
- Create: `trmnl_local/app/cache.py`
- Test: `trmnl_local/tests/test_cache.py`

**Interfaces:**
- Produces:
  ```python
  class ViewCache:
      def put(self, view: str, png: bytes) -> str              # returns filename
      def latest(self, view: str) -> tuple[str, bytes] | None  # (filename, png)
      def by_filename(self, filename: str) -> bytes | None
  def filename_for(png: bytes) -> str   # sha256 hex[:16] + ".png"
  ```
  Keeps the latest **two distinct** images per view; older ones are dropped from `by_filename`.

- [ ] **Step 1: Write the failing tests**
  - `test_put_and_latest`: `put("home", b"a")` → `latest("home") == (filename_for(b"a"), b"a")`.
  - `test_same_bytes_same_filename`: putting `b"a"` twice → same filename; `latest` unchanged.
  - `test_previous_image_still_served`: put `b"a"`, then `b"b"` → `by_filename(filename_for(b"a")) == b"a"`.
  - `test_third_image_evicts_oldest`: put a, b, c → `by_filename(fn(a)) is None`, b and c present.
  - `test_unknown_view`: `latest("x") is None`; `by_filename("nope.png") is None`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `"Cache rendered views"`.

### Task 6: Device entities and HA client

**Files:**
- Create: `trmnl_local/app/entities.py`, `trmnl_local/app/ha.py`
- Test: `trmnl_local/tests/test_entities.py`, `trmnl_local/tests/test_ha.py`

**Interfaces:**
- Produces:
  ```python
  # entities.py
  def build_entities(friendly_id: str, headers: Mapping[str, str], now_iso: str
                     ) -> list[tuple[str, str, dict]]   # (entity_id, state, attributes)
  # ha.py
  class HaClient:
      def __init__(self, session: aiohttp.ClientSession, token: str,
                   base: str = "http://supervisor") -> None
      async def set_state(self, entity_id: str, state: str, attributes: dict) -> None
      async def notify(self, title: str, message: str) -> None
      async def set_pairing_mode(self, on: bool) -> None
      async def dashboard_views(self, dashboard: str) -> list[str]
  ```

`build_entities` (prefix `trmnl_{friendly_id.lower()}`), skipping any whose header is missing:
| entity_id | state | attributes |
|---|---|---|
| `sensor.<p>_battery` | `Percent-Charged` | `unit_of_measurement: "%"`, `device_class: battery`, `state_class: measurement`, `friendly_name: "TRMNL <ID> battery"` |
| `sensor.<p>_battery_voltage` | `Battery-Voltage` | `V`, `device_class: voltage` |
| `binary_sensor.<p>_charging` | `on` if `Battery-Charging == "1"` or `USB-Connected == "true"`, else `off` | `device_class: battery_charging` |
| `sensor.<p>_wifi_signal` | `RSSI` | `dBm`, `device_class: signal_strength` |
| `sensor.<p>_last_seen` | `now_iso` | `device_class: timestamp` |
| `sensor.<p>_firmware` | `FW-Version` | — |

`HaClient` endpoints (header `Authorization: Bearer <token>`):
- `set_state`: `POST {base}/core/api/states/{entity_id}` body `{"state", "attributes"}`.
- `notify`: `POST {base}/core/api/services/persistent_notification/create` body `{"title","message"}`.
- `set_pairing_mode`: `GET {base}/addons/self/info` → `data.options`; set `pairing_mode`; `POST {base}/addons/self/options` body `{"options": <all options>}`.
- `dashboard_views`: websocket `{base→ws}/core/websocket`; receive `auth_required`, send `{"type":"auth","access_token":token}`, expect `auth_ok`; send `{"id":1,"type":"lovelace/config","url_path":dashboard}`; return `[v.get("path") or str(i) for i, v in enumerate(result["views"])]`.
- All raise `HaError` on non-2xx / failed auth.

- [ ] **Step 1: Write the failing tests**
  - `test_entities_from_x_headers`: headers `{"Percent-Charged":"87","Battery-Voltage":"4.01","Battery-Charging":"0","USB-Connected":"true","RSSI":"-61","FW-Version":"1.7.4"}`, friendly id `"A1B2C3"` → contains `("sensor.trmnl_a1b2c3_battery","87",…)` with `unit_of_measurement == "%"`; `binary_sensor.trmnl_a1b2c3_charging` state `"on"`; 6 entities.
  - `test_entities_skip_missing_headers`: only `RSSI` → wifi + last_seen only.
  - `test_ha.py` uses an `aiohttp` test server standing in for the Supervisor (pytest-aiohttp `aiohttp_server`), recording requests:
    - `test_set_state_posts_to_core_api`: path `/core/api/states/sensor.x`, bearer header, JSON body.
    - `test_set_pairing_mode_keeps_other_options`: info returns `{"data":{"options":{"dashboard":"d","pairing_mode":True}}}` → options POST body `{"options":{"dashboard":"d","pairing_mode":False}}`.
    - `test_dashboard_views`: fake websocket returns views `[{"path":"home"},{"title":"Energy"}]` → `["home","1"]`.
    - `test_http_error_raises`: server returns 401 → `HaError`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `"Report device sensors to Home Assistant"`.

### Task 7: Device API

**Files:**
- Create: `trmnl_local/app/protocol.py`
- Test: `trmnl_local/tests/test_protocol.py`

**Interfaces:**
- Consumes: `Settings`, `DeviceStore`, `choose_view`, `ViewCache`, `text_screen`/`encode_for_device`, `build_entities`, `HaClient` (only `set_state`, `notify`, `set_pairing_mode`).
- Produces:
  ```python
  def create_app(settings: Settings, store: DeviceStore, cache: ViewCache, ha: HaClient,
                 views: Callable[[], list[str]], clock: Callable[[], float] = time.time
                 ) -> web.Application
  ```
  `views()` returns the current view list (resolved at startup by Task 9).

Routes:
- `GET /api/setup`: pairing off → HTTP 200 `{"status":404,"message":"Pairing is off. Turn on pairing_mode in the TRMNL Local add-on."}`, store untouched. Pairing on → `store.pair(ID)`; in-memory pairing off; `await ha.set_pairing_mode(False)` and `ha.notify("TRMNL paired", f"TRMNL {ID} paired")` (failures logged, not fatal); respond `{"status":200,"api_key","friendly_id","image_url":"","message":"Paired"}`.
- `GET /api/display`: `store.authenticate` else 401. Index from `choose_view(...)` using headers `Update-Source`, `special_function`; save device (`view_since=now` if index changed, `last_request=now`). Image from `cache.latest(views()[index])`; if none (or no views) → `cache.put("__status__", encode_for_device(text_screen("Waiting for Home Assistant…")))`. Body: `{"status":0,"image_url":f"http://{request.host}/images/{fn}","filename":fn,"refresh_rate":refresh_minutes*60,"update_firmware":false,"reset_firmware":false,"special_function":"none"}`, plus `"action":"guest_mode"` when the request had `special_function: rewind`. Push `build_entities(...)` via `ha.set_state` in a background task (errors logged).
- `GET /images/{filename}`: authenticate else 401; `cache.by_filename` else 404; `image/png`.
- `POST /api/log`: authenticate else 401; log the body (truncate to 4 KB) at INFO; respond 200 `{}`.

- [ ] **Step 1: Write the failing tests** (pytest-aiohttp `aiohttp_client`; `FakeHa` records calls; cache pre-filled with views `["home","energy"]`; fixed clock):
  - `test_setup_pairs_and_turns_pairing_off`: first setup → `status 200`, key works for `/api/display`; `FakeHa.pairing_mode_calls == [False]`; second setup → `status 404`.
  - `test_setup_refused_outside_pairing_keeps_record`: settings `pairing_mode=False`, pre-paired device → setup `status 404`; old key still authenticates.
  - `test_display_requires_key`: wrong `Access-Token` → HTTP 401.
  - `test_display_response_shape`: `status 0`, `filename` matches `latest("home")`, `image_url == f"http://{host}/images/{filename}"` where host includes the test server port, `refresh_rate == 300`, `reset_firmware is False`, `update_firmware is False`, no `"action"`.
  - `test_tap_then_rewind`: `Update-Source: button` → `energy`'s filename; then `special_function: rewind` → `home`'s filename and `action == "guest_mode"`.
  - `test_display_without_cached_image_serves_text_screen`: empty cache → `status 0` and the image URL downloads a 1872×1404 PNG.
  - `test_image_requires_key_and_known_filename`: no key → 401; unknown filename → 404; valid → 200 `image/png`.
  - `test_display_pushes_battery`: `Percent-Charged: 55` → after `await asyncio.sleep(0)`, `FakeHa.states` contains `sensor.trmnl_<id>_battery` = `"55"`.
  - `test_log_requires_key_and_accepts_json`.
  - `test_never_resets_device`: across all the responses above, no body contains `"status": 500` or `reset_firmware: true`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `"Serve the TRMNL device API"`.

### Task 8: Renderer

**Files:**
- Create: `trmnl_local/app/renderer.py`
- Test: `trmnl_local/tests/test_renderer.py`

**Interfaces:**
- Consumes: `Settings`, `ViewCache`, `encode_for_device`, `text_screen`.
- Produces:
  ```python
  HEADER_PX = 56   # HA toolbar height clipped off the top; verified in Task 10
  class Renderer:
      def __init__(self, settings: Settings, cache: ViewCache,
                   ha_url: str = "http://homeassistant:8123",
                   chromium_path: str | None = "/usr/bin/chromium") -> None
      async def start(self) -> None          # launch browser, one page, reused
      async def render_view(self, view: str) -> None
      async def render_all(self, views: list[str]) -> None   # sequential; one failure doesn't stop others
      async def run_forever(self, views: Callable[[], list[str]]) -> None  # render_all every render_seconds
      async def close(self) -> None
  ```

Login: before the first navigation, `page.add_init_script` sets `localStorage`:
- `hassTokens` = `{"access_token": token, "token_type": "Bearer", "expires_in": 1800, "hassUrl": ha_url, "clientId": ha_url + "/", "expires": 9999999999999, "refresh_token": ""}`
- `dockedSidebar` = `"\"always_hidden\""`
- `selectedTheme` = `{"theme": settings.theme or "default", "dark": settings.dark_mode}` (JSON string)

Viewport `WIDTH × (HEIGHT + HEADER_PX)`. `render_view`: `goto(f"{ha_url}/{dashboard}/{view}", wait_until="networkidle")`, wait 1.5 s, screenshot with clip `(0, HEADER_PX, WIDTH, HEIGHT)`, `encode_for_device`, `cache.put(view, png)`. On any exception: log (without the token); if the view has no cached image yet, put `text_screen("Can't reach Home Assistant")`; otherwise keep the previous image.

- [ ] **Step 1: Write the failing tests** (marker `browser`; an aiohttp test server serves `/{dashboard}/{view}` as a static HTML page that writes `localStorage.getItem("hassTokens")` into the body and draws a black 100×100 box at y=HEADER_PX):
  - `test_renders_view_into_cache`: after `render_view("home")`, `cache.latest("home")` is a 1872×1404 PNG whose pixel (50, 50) is black (header clipped off).
  - `test_injects_token`: page text contains the token (read via the page before encoding: expose a `last_page_text` for tests, or assert through a second route the page calls with the token).
  - `test_failed_render_keeps_previous_image`: render ok, then stop the server and render again → `latest("home")` unchanged.
  - `test_failed_first_render_stores_text_screen`: unreachable URL → `latest("home")` exists.
- [ ] **Step 2:** `playwright install chromium` locally; run `pytest -m browser tests/test_renderer.py -v` with `chromium_path=None` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run → PASS. Also `pytest -m "not browser"` → all earlier tests PASS.
- [ ] **Step 5:** Commit `"Render dashboard views with headless Chromium"`.

### Task 9: Wiring and add-on packaging

**Files:**
- Create: `trmnl_local/app/main.py`, `trmnl_local/config.yaml`, `trmnl_local/build.yaml`, `trmnl_local/Dockerfile`, `trmnl_local/README.md`

**Interfaces:**
- Consumes: everything above. `main()` reads `SUPERVISOR_TOKEN` from the environment.

- [ ] **Step 1:** `app/main.py` `main()`: `load_settings()`; `DeviceStore("/data/devices.json")`; `ViewCache()`; `HaClient(session, os.environ["SUPERVISOR_TOKEN"])`; views = `settings.views` or `await ha.dashboard_views(settings.dashboard)` (on failure log and retry every 30 s in the background, starting with `[]`); `Renderer.start()`, `asyncio.create_task(renderer.run_forever(lambda: views))`; serve `create_app(...)` on `0.0.0.0:8099`. Logging at INFO to stdout. Entry: `python3 -m app.main`.
- [ ] **Step 2:** `config.yaml`:
  ```yaml
  name: TRMNL Local
  version: "0.1.0"
  slug: trmnl_local
  description: Show Home Assistant dashboards on a TRMNL X, fully local
  arch: [aarch64, amd64]
  startup: application
  init: false
  hassio_api: true
  homeassistant_api: true
  ports: {"8099/tcp": 8099}
  ports_description: {"8099/tcp": "TRMNL device API"}
  options: {access_token: "", dashboard: "", views: [], refresh_minutes: 5, rotate_minutes: 0,
            pairing_mode: true, theme: "", dark_mode: false, render_seconds: 60}
  schema: {access_token: password, dashboard: str, views: [str], refresh_minutes: "int(1,1440)",
           rotate_minutes: "int(0,1440)", pairing_mode: bool, theme: "str?", dark_mode: bool,
           render_seconds: "int(15,3600)"}
  ```
  `build.yaml`: `build_from: {aarch64: ghcr.io/home-assistant/aarch64-base-debian:bookworm, amd64: ghcr.io/home-assistant/amd64-base-debian:bookworm}`.
  `Dockerfile`: `ARG BUILD_FROM` / `FROM $BUILD_FROM`; `apt-get install -y --no-install-recommends python3 python3-venv chromium fonts-dejavu-core`; venv at `/opt/venv`; `pip install -r requirements.txt` (no `playwright install`: it uses `/usr/bin/chromium`); copy `app/`; `WORKDIR /`; `CMD ["/opt/venv/bin/python3", "-m", "app.main"]`.
- [ ] **Step 3:** `README.md`, the owner's whole setup: (1) add this repo as a local add-on (copy `trmnl_local/` to `/addons/` on the HA box) and install; (2) HA profile → Security → create a long-lived token, paste into `access_token`; set `dashboard`; start; (3) on the TRMNL X open the Wi-Fi setup portal, set Server to `http://<ha-ip>:8099`; (4) the device pairs and pairing mode turns off; (5) after a device reset, turn `pairing_mode` on and restart the add-on. Plus a note on building an e-ink theme and what each option does.
- [ ] **Step 4: Verify the image builds:** `docker build --build-arg BUILD_FROM=ghcr.io/home-assistant/amd64-base-debian:bookworm -t trmnl-local trmnl_local` → succeeds; `docker run --rm trmnl-local /opt/venv/bin/python3 -c "import app.main"` → exits 0.
- [ ] **Step 5:** Run `pytest -m "not browser"` → PASS.
- [ ] **Step 6:** Commit `"Package the Home Assistant add-on"`.

### Task 10: On-device verification and tuning

No new tests; this is the check against real HA and a real TRMNL X. The owner does the steps that need the device; record findings in `trmnl_local/README.md` under "Verified with".

- [ ] **Step 1:** Install the add-on on the owner's HA (README steps). Add-on log shows the resolved view list and one render per view without errors.
- [ ] **Step 2:** Point the TRMNL X at `http://<ha-ip>:8099`. Expected: device pairs, HA shows "TRMNL paired", add-on options now show `pairing_mode: false`, the first view appears.
- [ ] **Step 3:** Check the image: HA's toolbar and sidebar are not visible and nothing is cut off at the top. If not, correct `HEADER_PX` (measure in the add-on's saved screenshot) and the sidebar handling; commit.
- [ ] **Step 4:** Right tap → next view; left tap → previous view; timer wake with `rotate_minutes: 0` → same view, and the device log shows no redraw when nothing changed.
- [ ] **Step 5:** HA shows `sensor.trmnl_<id>_battery` etc.; put the battery sensor on the dashboard and see it on the screen after the next render.
- [ ] **Step 6:** Judge text crispness and gray rendering on the panel. If dithered text looks fuzzy, change the strategy order in `encode_for_device` (e.g. `none` first for flat UI) and commit with the reason.
- [ ] **Step 7:** Stop HA Core briefly → device keeps the last image (or shows "Can't reach Home Assistant"), no reset; start HA → images resume within one `render_seconds` cycle.
- [ ] **Step 8:** From another machine, `curl http://<ha-ip>:8099/images/<filename>` without headers → 401; `curl http://<ha-ip>:8099/api/setup -H "ID: 00:11:22:33:44:55"` → `"status":404`.
- [ ] **Step 9:** Commit README findings `"Record on-device verification"`.
