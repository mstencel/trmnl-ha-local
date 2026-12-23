# TRMNL Local

Show your Home Assistant dashboards on a TRMNL X, fully local. A Home Assistant add-on that acts as
the TRMNL server for your device: no TRMNL account, no cloud, nothing leaves your network.

[![Add repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fmstencel%2Ftrmnl-ha-local)

## TOC

- [Overview](#overview)
- [How it works](#how-it-works)
- [Features](#features)
- [Installation](#installation)
  - [Install the add-on](#install-the-add-on)
  - [Point the TRMNL at it](#point-the-trmnl-at-it)
- [Configuration](#configuration)
- [Device entities](#device-entities)
- [Preview page](#preview-page)
- [Automations](#automations)
- [Designing for e-ink](#designing-for-e-ink)
- [Endpoints](#endpoints)
- [Troubleshooting](#troubleshooting)
- [Development](#development)
- [License](#license)

## Overview

You design a dashboard in Home Assistant as usual. The add-on opens it in a headless browser,
screenshots each view, turns the screenshots into 16-level grayscale images the e-ink panel can
draw, and serves them to the device over TRMNL's device API. The device's firmware stays
unmodified: you only change its server address once.

Built and tested on the TRMNL X (10.3″, 1872×1404, 16 grays). It also makes images for the TRMNL OG
(800×480, 4 grays), the TRMNL BWRY (black, white, yellow, red) and the TRMNL Frame (Spectra 6
colors), picked automatically from what the device reports, and for custom panels. Those are not
yet tested on real devices.

## How it works

```mermaid
flowchart LR
    HA["Home Assistant<br/>your dashboard"] -->|screenshot every 60 s| Addon["TRMNL Local add-on<br/>headless Chromium"]
    Addon -->|"image + when to wake next"| Device["TRMNL X"]
    Device -->|"battery, Wi-Fi, taps"| Addon
    Addon -->|"sensor.trmnl_*"| HA
```

The device wakes on a timer (or a tap), asks the add-on what to show, downloads the image only if
it changed, and goes back to sleep. Screenshots are taken in the background, so each wake is short.

## Features

- **Your dashboard, your design**: any Lovelace dashboard, laid out and styled in Home Assistant.
- **Touch bar navigation**: tap right for the next view, left for the previous one.
- **Optional rotation**: move to the next view every N minutes.
- **Landscape or portrait**: hang it either way; the dashboard is laid out to match.
- **Other TRMNL devices**: OG grays, BWRY and Frame colors (dithered to the panel's exact colors),
  detected automatically.
- **Night mode**: sleeps from 22:00 to 06:00 (configurable) with an optional night view and a
  "Sleeping until 06:00" footer; a tap still shows fresh values.
- **Battery in Home Assistant**: battery, charging, Wi-Fi signal and firmware as entities.
- **Low battery warning** on the screen, and faster updates while charging (both configurable).
- **No redraw when nothing changed**: images are named by their content, so the device skips them.
- **Safe pairing**: a device can only pair while pairing mode is on, and it turns itself off after.
  A device that was paired before reconnects by itself after a reinstall or restore.
- **Preview page** in Home Assistant's sidebar: every view exactly as the device gets it, with
  **Render now** buttons.
- **Automations**: let helpers pick the view or the refresh interval, re-render on demand with a
  `trmnl_render` event, and react to taps.
- **Light on your server**: no screenshots at night while the device sleeps.
- **Fast install**: prebuilt images for Raspberry Pi (aarch64) and PCs (amd64).

## Installation

### Install the add-on

1. Click the button above, or in Home Assistant go to **Settings → Add-ons → Add-on store → ⋮ →
   Repositories** and add `https://github.com/mstencel/trmnl-ha-local`.
2. Reload the page and install **TRMNL Local**.
3. Create a long-lived access token: your profile (bottom left) → **Security** → **Long-lived
   access tokens** → **Create token**.
4. In the add-on's **Configuration** tab set `access_token` and `dashboard` (the dashboard's URL
   path, e.g. `dashboard-energy`; `lovelace` for the default dashboard). Save and start.
5. Check the **Log** tab: it lists the dashboard's views and a `Rendered …` line for each.

### Point the TRMNL at it

1. On the device, tap the middle of the touch bar → **Settings…** → **Wi-Fi & Settings…** and
   confirm. It opens a Wi-Fi network called `TRMNL-xxxx`.
2. Join it from a laptop or phone and open **http://4.3.2.1** in a browser (on a phone, dismiss
   the pop-up first; it often blocks pasting).
3. Leave Wi-Fi as it is. Go to **Advanced Settings → Server** and set **API server** to
   `http://<your HA IP>:8099`. Save, then **Done**.
4. The device pairs within a minute: Home Assistant shows a "TRMNL paired" notification and your
   first view appears.

## Configuration

| Option | Default | Description |
|---|---|---|
| `access_token` | | Long-lived token the add-on's browser uses to open your dashboard |
| `dashboard` | | Dashboard URL path; a pasted full address works too |
| `views` | all | Views shown during the day, in order; empty = every view of the dashboard |
| `refresh_minutes` | 5 | How often the device wakes up |
| `refresh_minutes_charging` | 0 | How often it wakes on USB power; 0 = same as `refresh_minutes` |
| `rotate_minutes` | 0 | Move to the next view after N minutes; 0 = only on taps |
| `pairing_mode` | on | Lets one device pair; turns itself off after |
| `night_start` / `night_end` | 22:00 / 06:00 | Night window (your HA time zone); empty = off |
| `night_view` | | The view shown at night (it can also be one of the day views); empty = keep the current view |
| `low_battery_percent` | 15 | Show a "please charge" strip at or below this; 0 = never |
| `show_updated` | off | "Updated HH:MM" in a corner (redraws every wake, uses more battery) |
| `updated_position` | bottom_right | Corner for the "Updated" label: `bottom_right`, `bottom_left`, `top_right`, `top_left` |
| `theme` / `dark_mode` | | HA theme to render with |
| `render_seconds` | 60 | How often each view is re-screenshotted (paused at night) |
| `settle_seconds` | 1.5 | Wait after the page loads before the screenshot; raise it for cards that draw late |
| `view_entity` | | Helper whose state, when it names a view, picks the view (see [Automations](#automations)) |
| `refresh_entity` | | Helper whose number (> 0) sets the daytime refresh in minutes |
| `orientation` | landscape | How the screen hangs: `landscape`, `portrait`, or `_flipped` if the picture is upside down |
| `zoom` | auto | Enlarges the dashboard; 0 = automatic (2 on the X, so it is laid out like a 936×702 screen; 1 on 800×480 screens) |
| `screen` | auto | `auto` = what your device reports (TRMNL X, OG, BWRY, Frame); or `x`, `og`, `bwry`, `custom` |
| `custom_width` / `custom_height` | 800 / 480 | Only with `screen: custom` |
| `custom_palette` | gray4 | Only with `screen: custom`: `gray2`, `gray4`, `gray16`, `bwr`, `bwry`, `spectra6`. With `auto` the palette comes from the device (16 grays on the X) |
| `custom_max_kb` | 90 | Only with `screen: custom`: the largest image the device accepts (90 without PSRAM, 750 with) |

## Device entities

Updated each time the device checks in (`<id>` is the device's friendly id, shown in the log):

| Entity | Value |
|---|---|
| `sensor.trmnl_<id>_battery` | Charge in % |
| `sensor.trmnl_<id>_battery_voltage` | Battery voltage |
| `binary_sensor.trmnl_<id>_charging` | On USB power or charging |
| `sensor.trmnl_<id>_wifi_signal` | RSSI in dBm |
| `sensor.trmnl_<id>_last_seen` | Last check-in |
| `sensor.trmnl_<id>_firmware` | Firmware version |

Home Assistant doesn't keep them across its restarts; the add-on re-sends them within a minute.

## Preview page

The add-on adds **TRMNL** to Home Assistant's sidebar. It shows every view exactly as the device
gets it (1872×1404, 16 grays), when it was rendered, how long it took and the last error, plus your
devices with their battery. Use it to tune `zoom`, your theme and layouts without waking the device.
**Render now** (per view) and **Render all now** take fresh screenshots right away.

## Automations

The device only fetches at its next wake, so anything below shows within `refresh_minutes`
(or after a tap); at night it waits until morning.

**Show a view when something happens**: create an `input_select.trmnl_view` with your view paths
(as in the view's URL, or its number) plus `auto`, set `view_entity: input_select.trmnl_view`, then:

```yaml
automation:
  - alias: TRMNL shows the garage while it is open
    triggers:
      - trigger: state
        entity_id: cover.garage
    actions:
      - action: input_select.select_option
        target: { entity_id: input_select.trmnl_view }
        data:
          option: "{{ 'garage' if trigger.to_state.state == 'open' else 'auto' }}"
```

**Refresh faster while something is going on**: create an `input_number.trmnl_refresh`
(minutes, 0 = default), set `refresh_entity: input_number.trmnl_refresh` and change it from an
automation, e.g. to 1 while the car is charging.

**React to taps**: left and right taps fire `trmnl_tap` with `device`, `direction` (`next` or
`previous`: which side was tapped) and `view`. The middle tap opens the device's menu and never
reaches the add-on.

```yaml
triggers:
  - trigger: event
    event_type: trmnl_tap
    event_data: { direction: previous }
```

**Render the latest values right after they change**: fire a `trmnl_render` event (all views, or
one with `view`). The device picks the new image up at its next wake or tap.

```yaml
automation:
  - alias: TRMNL renders the energy view when the daily total updates
    triggers:
      - trigger: state
        entity_id: sensor.energy_today
    actions:
      - event: trmnl_render
        event_data: { view: energy }
```

**Alert when the device goes quiet** (flat battery, out of Wi-Fi). Use a limit longer than your
night window, since the device sleeps through the night:

```yaml
triggers:
  - trigger: template
    value_template: >
      {% set seen = as_datetime(states('sensor.trmnl_<id>_last_seen'), None) %}
      {{ seen is not none and now() - seen > timedelta(hours=9) }}
```

## Designing for e-ink

- Use a light, high-contrast theme and leave `dark_mode` off: colors become grays, and a mostly
  black screen leaves more ghosting on e-ink.
- With the default `zoom` of 2, design for a 936×702 layout (702×936 in portrait). Large
  numbers read best.
- A panel or grid view sized for the screen works better than a scrolling masonry view.
- Put the battery entity on a view so you can see it on the device.

**An e-ink theme.** HA's default theme has light-gray cards, thin gray text and shadows, which
come out washed-out in 16 grays. Add this theme to `configuration.yaml`, restart Home Assistant
(or call `frontend.reload_themes`), set `theme: eink` in the add-on and press **Render all now**
in the TRMNL sidebar. It only affects the screenshots; your own Home Assistant keeps its theme.

```yaml
frontend:
  themes:
    eink:
      primary-background-color: "#ffffff"
      secondary-background-color: "#ffffff"
      card-background-color: "#ffffff"
      ha-card-background: "#ffffff"
      ha-card-box-shadow: "none"
      ha-card-border-width: "2px"
      ha-card-border-color: "#000000"
      primary-text-color: "#000000"
      secondary-text-color: "#333333"
      divider-color: "#000000"
      state-icon-color: "#000000"
      primary-color: "#000000"
      accent-color: "#000000"
```

## Endpoints

The device API the add-on serves on port 8099 (TRMNL's protocol):

- **`GET /api/setup`**: pairs a device while pairing mode is on; otherwise refused.
- **`GET /api/display`**: what to show (`image_url`, `filename`) and when to wake (`refresh_rate`).
  Reads the battery and Wi-Fi headers into Home Assistant.
- **`GET /images/<filename>`**: the image, for paired devices only.
- **`POST /api/log`**: device logs, written to the add-on's log.

Every endpoint but `/api/setup` requires the device's `ID` and `Access-Token`. The preview page
runs on port 8098 and only answers Home Assistant's ingress proxy.

## Troubleshooting

- **"Waiting for Home Assistant…"**: no screenshot yet, or the dashboard has no views. Check the
  log; `config_not_found` means the `dashboard` path is wrong. Auto-generated dashboards have no
  views: take control of the dashboard first.
- **"Home Assistant login failed"**: the access token is wrong or was revoked.
- **"Can't reach Home Assistant"**: the add-on can't open the dashboard; check the log.
- **The device doesn't pair**: turn `pairing_mode` on, restart the add-on, tap the device.
- **Text too small or too big**: change `zoom`.
- **Charts or calendars half-drawn**: raise `settle_seconds`.
- **Not sure what the device shows**: open **TRMNL** in the sidebar.

## Development

```
cd trmnl_local
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
playwright install chromium
pytest
```

**Releasing:** bump `version` in `trmnl_local/config.yaml`, add a `## <version>` entry to
`trmnl_local/CHANGELOG.md`, and push. GitHub runs the tests, checks the changelog entry and
publishes the images to `ghcr.io/mstencel/{arch}-trmnl-local`.

Design notes: [`docs/superpowers/specs`](docs/superpowers/specs).

## License

[MIT](LICENSE) © 2026 Miroslav Štencel
