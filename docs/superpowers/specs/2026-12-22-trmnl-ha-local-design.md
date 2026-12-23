# TRMNL X ← Home Assistant, fully local — design

Date: 2026-12-22

## Intent

The owner has a TRMNL X (10.3″ grayscale e-ink, battery, touch bar) and wants it to show
Home Assistant dashboards. TRMNL's own route (cloud account, plugins, the official HA add-on that
pushes screenshots to TRMNL's cloud) is rejected for three reasons:

1. **Looks** — TRMNL's plugin layouts are ugly. The owner wants to design the screen in HA itself.
2. **Setup** — too many steps and accounts. Setup must be quick and comfortable.
3. **Security** — TRMNL's infrastructure has had breaches; nothing about the home (screenshots, HA
   tokens, device data) may leave the local network.

This project is a **Home Assistant add-on** that acts as the TRMNL server for the device: it
screenshots an HA dashboard and serves it over TRMNL's device API. The firmware is unchanged; the
device is pointed at the add-on through the "Server" field of its Wi-Fi setup portal.

## Role of the device (agreed)

The TRMNL X is a **"state of the house" screen on battery**: values that change slowly
(temperatures, energy today, open windows, calendar, weather, device batteries), refreshed every
few minutes, lasting weeks per charge. Live values every 5–30 s go on a separate LCD panel
(reTerminal or a wall tablet) running the HA frontend in a browser — **out of scope here**.

## Goals

- Show a dashboard the owner builds in HA (a normal Lovelace dashboard) on the TRMNL X.
- **Views (tabs) of the dashboard, navigated with the touch bar**: right tap → next view, left
  tap → previous view. A timer wake refreshes the view already on screen (owner's decision: an
  unchanged screen costs no redraw, which matters most for battery).
- **Automatic rotation as an opt-in setting**: when enabled, timer wakes move to the next view
  every `rotate_minutes`.
- **Device battery in HA**: the add-on publishes the device's battery and Wi-Fi data as HA
  entities, so the owner can put them on the dashboard (and therefore on the screen), alert on low
  battery, and see history.
- Setup: install add-on → set dashboard + token in its options → enter the add-on's address in
  the device's setup portal. Nothing else.
- Everything stays on the LAN; no outbound internet traffic from the add-on.

## Non-goals

- No firmware changes.
- No live (5–30 s) updates on battery; no always-on mode.
- No layout editor or templates in the add-on — layout is done in HA.
- No firmware updates (OTA) served by the add-on; the device's firmware is updated as it is today
  (USB or otherwise). The add-on never sets `update_firmware`.
- Not a general BYOS server: one household, one or a few TRMNL devices, HA dashboards only.
- Not compatible with TRMNL's cloud or Terminus; not a replacement for them.

## Anti-goals (failure even if it works)

- Any traffic to trmnl.app/trmnl.com or other internet hosts.
- Images of the home served to anyone on the LAN who asks (images and API need the device's key).
- The HA token stored anywhere but the add-on's own options.
- Ugly output: blurry, badly dithered, wrong size, or HA's sidebar/header visible on the screen.
- Setup that needs a terminal, Docker commands, or editing YAML files by hand.

## Approaches considered

| Approach | Trade-off | Verdict |
|---|---|---|
| **A. One HA add-on: screenshot + TRMNL device API** | We write and maintain a few hundred lines; one install, one config, fully local | **Chosen** |
| B. Puppet add-on (screenshots) + Terminus or LaraPaper (TRMNL server) | No code, but 2–3 services to wire up; Terminus needs PostgreSQL + Valkey + Sidekiq, is beta, can't screenshot web pages and may not send HA auth | Rejected: against "quick setup", more third-party code on the LAN |
| C. Firmware renders the dashboard on the device | Big firmware work, HA token on the device, shorter battery life; can't render Lovelace on an ESP32 | Rejected |
| TRMNL's official HA Screenshot plugin | Sends screenshots to TRMNL's cloud | Rejected: violates goal 3 |

## How the device talks to a server (facts from this firmware)

All in `trmnl-firmware` (this design was written against commit `10bcebb`):

- Base URL is the portal's "Server" field (`PREFERENCES_API_URL`, default `https://trmnl.app`).
  Plain `http://` works (`lib/trmnl/include/http_client.h`).
- `GET /api/setup` — headers `ID` (MAC), `FW-Version`, `Model`, `Width`, `Height`, `RSSI`.
  Response JSON: `status` (200), `api_key`, `friendly_id`, `image_url`, `message`
  (`lib/trmnl/src/parse_response_api_setup.cpp`).
- `GET /api/display` — headers in `lib/trmnl/src/api-client/request_headers.cpp`: `ID`,
  `Access-Token`, `Refresh-Rate`, `Battery-Voltage`, `Battery-Charging`, `USB-Connected`,
  `Percent-Charged`, `Battery-Health`, `Battery-Temp`, `Battery-Capacity`, `RSSI`, `WiFi-Band`,
  `FW-Version`, `Model`, `Width`, `Height`, `Image-Cached`, and `special_function` (`rewind` on a
  left tap). Response JSON (`lib/trmnl/src/parse_response_api_display.cpp`): `status`,
  `image_url`, `filename`, `refresh_rate`, `special_function`, `action`, `update_firmware`,
  `reset_firmware`, …
- Image download sends `ID` and `Access-Token` headers (`buildImageHeaders`).
- The device caches images by `filename` and skips the download if it already has that file —
  `filename` must change whenever the image content changes.
- Right tap = a normal `/api/display` request ("next"). Left tap = `special_function: rewind`;
  the response handling is in `src/display_session.cpp` (`case SF_REWIND`). Taps keep the device
  awake ~20 s for more taps (`src/touchbar_actions.cpp`).
- `POST /api/log` — device logs (JSON).

## Design

### Packaging

- HA add-on (repository with one add-on), amd64 + aarch64 images, containing headless Chromium.
- Language: **Python** (aiohttp server, Playwright for Chromium, Pillow for image processing).
  *Builder's call to change; mine for now.*
- Listens on one port on the LAN (default `8099`), plain HTTP. The device can't verify TLS
  certificates anyway (`setInsecure()`), so HTTPS would add nothing on the LAN.

### Add-on options (the whole setup)

- `access_token` — an HA long-lived access token the owner creates in their HA profile; used only
  by the headless browser to log in to the HA frontend.
- `dashboard` — dashboard path, e.g. `trmnl` (→ `/trmnl/<view>`).
- `views` — optional list of view paths to rotate through; default: all views of the dashboard.
- `refresh_minutes` — how often the device wakes (default 5).
- `rotate_minutes` — 0 (default) = no automatic rotation; otherwise timer wakes move to the next
  view once this many minutes have passed on the current one.
- `pairing_mode` — see Pairing.
- `theme` — optional HA theme to apply (owner can create a high-contrast e-ink theme).
- `dark_mode` — off by default.

### Screenshots

- Chromium keeps the HA frontend open, logged in with the token, at the size the device reports
  in `Width`/`Height`, with HA's sidebar and header hidden (kiosk-style URL parameters or injected
  CSS).
- **Background renderer + cache** (my call, from the review): the add-on re-renders every view
  on its own schedule (default every 60 s; builder to tune for Pi load) and `/api/display` answers
  instantly from the cache. Wakes stay short (the device keeps Wi-Fi on while it waits — on the
  5 GHz modem path for up to 60 s), and taps feel immediate. Cost: an image can be up to one
  render cycle old, which is fine for slow-changing values. Rendering after each view settles:
  wait for network idle + a short delay; builder to tune.
- Image: converted to grayscale, sized exactly to the device, reduced to **16 gray levels (4-bit)
  with dithering** tuned for e-ink, saved as PNG. *Confirm the X's bit depth in
  `src/color_reduce.cpp` / the display driver; adjust if it's 2-bit.* — Confirmed by the
  review: `src/png_render.cpp` handles 4-bit gray natively on the X.
- **The PNG must be ≤ 750,000 bytes** (`MAX_IMAGE_SIZE` in the firmware's `include/config.h` for
  PSRAM boards). Error-diffusion dithering at 1872×1404, 4-bit can exceed it: the pipeline must
  check the size and fall back (e.g. ordered dithering or fewer gray levels) when it does.
- `filename` = hash of the image bytes, so unchanged screens are not downloaded or redrawn.

### Rotation and touch bar

- The add-on keeps a per-device pointer to the current view.
- The device's `Update-Source` header says what woke it (`timer`, or the touch bar's GPIO wake —
  values from `lib/trmnl/src/logging_parsers.cpp`).
  - `Update-Source: timer` → same view (or next view, if `rotate_minutes` is set and has elapsed).
  - Any other wake without `special_function` → right tap → next view.
  - `special_function: rewind` → left tap → previous view.
  - Caveat for the builder: while the device stays awake after a tap, a refresh that falls due
    is sent with the original (GPIO) wake reason and would count as "next"; with a 5-minute
    refresh and ~20 s awake window this is rare, but handle it if it shows up (e.g. ignore a
    "next" that arrives ≥ `refresh_minutes` after the previous request). Closing the touch-bar
    menu also fetches a screen; it should not move the view — check what it sends.
  Response for rewind follows what `case SF_REWIND` in `src/display_session.cpp` expects
  (`special_function: "rewind"`, `action: "guest_mode"`, `image_url`, `filename`).
- `refresh_rate` = `refresh_minutes × 60`.
- **`image_url` must have the same origin as the Server URL the device was given**: the device
  sends `ID`/`Access-Token` with the image request only then (`isSameOrigin` in the firmware's
  `src/services/http_retry_request.cpp`). Build `image_url` from the request's `Host` header.

### Pairing and access control

- (My call, from the review.) `/api/setup` succeeds **only while `pairing_mode` is on** in the
  add-on options. It is on after a fresh install. A successful setup creates (or replaces) that
  MAC's record with a new random `api_key` and turns `pairing_mode` off again (through the
  Supervisor API), with an HA notification "TRMNL <MAC> paired".
- Outside pairing mode, every `/api/setup` is rejected (non-200 status) — **including from a MAC
  that is already paired**. Returning the stored key to anyone presenting a known MAC would hand
  the images to anyone on the LAN. After a device reset, the owner turns `pairing_mode` on once.
- Unpairing: removing a device = turning `pairing_mode` on and re-pairing, or a `forget_devices`
  option; builder's call.
- `/api/display`, `/api/log` and image URLs require a matching `ID` + `Access-Token`; images are
  served only to the device they were made for.
- Device records (MAC, api_key, current view) persist in the add-on's `/data`.

### Battery and device entities in HA

- On every `/api/display`, the add-on writes entities through HA's REST API using the Supervisor
  token (`POST /api/states/...`), per device:
  - `sensor.trmnl_<id>_battery` (%, from `Percent-Charged`)
  - `sensor.trmnl_<id>_battery_voltage`
  - `binary_sensor.trmnl_<id>_charging` (from `Battery-Charging` / `USB-Connected`)
  - `sensor.trmnl_<id>_wifi_signal` (RSSI)
  - `sensor.trmnl_<id>_last_seen` (timestamp)
  - `sensor.trmnl_<id>_firmware`
- Known limitation: states written this way have no unique ID and disappear after an HA restart
  until the next wake. Acceptable for v1; MQTT discovery is the upgrade path if it bothers.
- The screenshot for a wake may show the previous wake's battery value (it is written in the same
  request). Accepted.

### Logs

- `/api/log` bodies go to the add-on's log (visible in the HA add-on page). No other storage.

## Battery

- No hard battery-life target (my call: "weeks per charge" is a hope, not a spec). The 5-minute
  default stands. The battery entity's history in HA is the measurement; the owner tunes
  `refresh_minutes` from it.

## Release form and scope (my calls)

- Personal **local add-on** built on the HA box from the repo (Chromium from the base image's
  package manager, no compiling). No public registry or CI for v1.
- **TRMNL X only** for v1. The design does not prevent other models later (size comes from
  `Width`/`Height`), but bit depth, size limits and dithering are tuned and tested only for the X.

## Constraints

- Must work with the current firmware unmodified (≥ the commit above).
- Must run on typical HA hardware, including a Raspberry Pi 4/5 (Chromium memory: keep one
  browser instance, reuse the page).
- No outbound internet access needed at runtime.

## Left to the builder

- Exact Chromium settle/wait strategy and dithering algorithm (judge by looking at real output on
  the device).
- How to hide HA's header/sidebar robustly across HA versions.
- The pairing approval UX within the rule above.
- Error screen when HA is unreachable or the token is wrong (keep the device's last image and
  return a longer `refresh_rate`, or a simple text error image — builder's call).
- Test strategy: protocol responses can be unit-tested against the firmware's parsers' expectations;
  image output checked by eye on the device.

## Addendum (2026-12-22): night mode

Approved by the owner. Goal: save battery overnight; the device doesn't wake between `night_start`
and `night_end` unless tapped.

- Options: `night_start` (default `22:00`), `night_end` (default `06:00`), `night_view` (default
  empty). Empty start or end = night mode off. Times are local (the add-on's `TZ`, set by HA).
- A non-tap request inside the window gets the night screen: `night_view`'s latest render if set,
  else the current view's latest render, with a footer strip "Sleeping until HH:MM · updated HH:MM",
  and `refresh_rate` = seconds until `night_end` (at least 60).
- A tap at night (touch-bar wake or `rewind`) navigates as by day (`choose_view`), gets the same
  footer, and also sleeps until `night_end`.
- `night_view` is excluded from the day views and rendered in addition to them.
- Approaches considered: last image only (no new info, can't tell it's paused); a fixed
  add-on-drawn summary (not designable in HA); a night tab designed in HA plus footer — chosen.

## Addendum (2026-12-22): release 0.4.0

Approved by the owner: `refresh_minutes_charging` (default 0 = off; night sleep still wins),
`low_battery_percent` (default 15, 0 = off; footer "Battery N % — please charge", not while
charging), `show_updated` (default off; corner label with the check-in time, so it redraws every
wake), option help texts (`translations/en.yaml`), `init: true` for clean stops, DejaVu font for
screen text, GitHub Actions on Node 24.

## Addendum (2026-12-22): release 0.5.0

Approved by the owner (all six of the reviewed suggestions):

- **Preview page** in HA's sidebar via ingress (separate port 8098, accepted only from the ingress
  proxy 172.30.32.2): each view's latest image, render time, duration, last error; paired devices.
- **Sensors survive HA restarts**: each device's last headers are stored with it; every render
  cycle re-posts its entities with `last_seen` = its real last check-in. No MQTT.
- **No renders at night**: a render cycle is skipped when both now and now + 5 min are inside the
  night window (so rendering resumes 5 min before `night_end`). A tap at night renders the shown
  view on demand before answering. Renders are serialized with a lock (one Chromium page).
- **`settle_seconds`** (default 1.5): wait after the page loads before the screenshot.
- **`view_entity`**: if its state names a view, that view is shown at the next wake (overrides
  navigation and `night_view`); any other state = normal behavior. Read on every request;
  failures ignored.
- **`refresh_entity`**: a number > 0 sets the daytime refresh in minutes (over the charging rate);
  night sleep still wins.
- **Tap events**: `trmnl_tap` with `device`, `direction` (`next`/`previous`), `view`. The middle
  tap never reaches the add-on (it opens the device's menu locally).
- Limit, stated to the owner: the add-on can't wake the device; anything from HA shows at the
  device's next wake.

## Addendum (2026-12-22): releases 0.6.0 and 0.7.0

- 0.6.0: `orientation` (landscape, portrait, `_flipped` variants): the dashboard is laid out the way
  the screen hangs and turned into the panel's landscape frame in the add-on, so the firmware's own
  one-way portrait handling isn't relied on. Review fixes: helper reads ≤ 2 s, night on-demand
  render ≤ 8 s (cached image sent instead), so answers stay under the device's 15 s timeout; tap
  detection uses the refresh the device was given; refresh helper values clamped.
- 0.7.0: forced renders. Sidebar buttons (POST `render`, 303 back to `./`), and a `trmnl_render`
  event (optional `view`) caught over HA's websocket with automatic reconnect. The add-on can't
  wake the device: a forced render reaches it at the next wake or tap.

## Addendum (2026-12-23): release 0.9.0, other screens and colors

- `screen: auto` (default) uses the most recently seen device's reported Model/Width/Height:
  X-class models 16 grays / 750 KB, OG 4 grays / 90 KB, OG BWRY (`og_4clr`) black-white-yellow-red /
  90 KB, Frame (`trmnl_frame`) Spectra 6 / 5.5 MB; unknown models 4 grays / 90 KB. Before any
  report: the X. A screen change re-renders all views.
- Fixed presets `x`, `og`, `bwry`; `custom` with width, height, palette, size limit. No fixed
  Frame preset: its resolution isn't in this firmware's code (it's in the display library), so
  Frames rely on auto or custom.
- The firmware maps each pixel to the nearest panel color without dithering (color_reduce.cpp),
  so the add-on sends indexed PNGs already dithered to the exact palette.
- `zoom` 0 = automatic: 2 when the long side ≥ 1500 px, else 1.
- With several paired devices of different screens, all get the most recent device's screen;
  per-device rendering is out of scope.

## Addendum (2026-12-23): release 0.10.0

Owner's model, replacing the 0.2.0 rule that took `night_view` out of the day views: `views` are
what is shown during the day (empty = all dashboard views), `night_view` is the one view shown at
night, and the same view may be both. To keep the night view for nights only, list `views`
without it.
