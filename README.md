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

Built for the TRMNL X (10.3″, 1872×1404, 16 grays). Other TRMNL models are untested.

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
- **Night mode**: sleeps from 22:00 to 06:00 (configurable) with an optional night view and a
  "Sleeping until 06:00" footer; a tap still shows fresh values.
- **Battery in Home Assistant**: battery, charging, Wi-Fi signal and firmware as entities.
- **Low battery warning** on the screen, and faster updates while charging (both configurable).
- **No redraw when nothing changed**: images are named by their content, so the device skips them.
- **Safe pairing**: a device can only pair while pairing mode is on, and it turns itself off after.
  A device that was paired before reconnects by itself after a reinstall or restore.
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
| `views` | all | Views to show, in order; empty = every view of the dashboard |
| `refresh_minutes` | 5 | How often the device wakes up |
| `refresh_minutes_charging` | 0 | How often it wakes on USB power; 0 = same as `refresh_minutes` |
| `rotate_minutes` | 0 | Move to the next view after N minutes; 0 = only on taps |
| `pairing_mode` | on | Lets one device pair; turns itself off after |
| `night_start` / `night_end` | 22:00 / 06:00 | Night window (your HA time zone); empty = off |
| `night_view` | | A view shown only at night; empty = keep the current view |
| `low_battery_percent` | 15 | Show a "please charge" strip at or below this; 0 = never |
| `show_updated` | off | "Updated HH:MM" in a corner (redraws every wake, uses more battery) |
| `theme` / `dark_mode` | | HA theme to render with |
| `render_seconds` | 60 | How often each view is re-screenshotted |
| `zoom` | 2 | Enlarges the dashboard; at 2 it is laid out like a 936×702 screen |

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

They are not stored by Home Assistant across its restarts; they come back at the next check-in.

## Designing for e-ink

- Use a light, high-contrast theme. Colors become grays.
- With the default `zoom` of 2, design for a 936×702 layout. Large numbers read best.
- A panel or grid view sized for the screen works better than a scrolling masonry view.
- Put the battery entity on a view so you can see it on the device.

## Endpoints

The device API the add-on serves on port 8099 (TRMNL's protocol):

- **`GET /api/setup`**: pairs a device while pairing mode is on; otherwise refused.
- **`GET /api/display`**: what to show (`image_url`, `filename`) and when to wake (`refresh_rate`).
  Reads the battery and Wi-Fi headers into Home Assistant.
- **`GET /images/<filename>`**: the image, for paired devices only.
- **`POST /api/log`**: device logs, written to the add-on's log.

Every endpoint but `/api/setup` requires the device's `ID` and `Access-Token`.

## Troubleshooting

- **"Waiting for Home Assistant…"**: no screenshot yet, or the dashboard has no views. Check the
  log; `config_not_found` means the `dashboard` path is wrong. Auto-generated dashboards have no
  views: take control of the dashboard first.
- **"Home Assistant login failed"**: the access token is wrong or was revoked.
- **"Can't reach Home Assistant"**: the add-on can't open the dashboard; check the log.
- **The device doesn't pair**: turn `pairing_mode` on, restart the add-on, tap the device.
- **Text too small or too big**: change `zoom`.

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
