# TRMNL Local

Shows a Home Assistant dashboard on a TRMNL X without TRMNL's cloud. The add-on screenshots
your dashboard's views and serves them to the device on your network. Nothing leaves your LAN.

## Setup

1. **Install the add-on.** In HA go to Settings → Add-ons → Add-on store → ⋮ → Repositories,
   add `https://github.com/mstencel/trmnl-ha-local`, reload the page and install
   **TRMNL Local**. The first install builds the add-on on your machine (5–15 minutes on a Pi).
2. **Create a token.** Click your profile (bottom left) → Security → Long-lived access tokens →
   Create token. Paste it into the add-on's `access_token` option.
3. **Pick a dashboard.** Set `dashboard` to the dashboard's URL path (the part after the host,
   e.g. `trmnl` for `http://homeassistant.local:8123/trmnl/0`). Start the add-on.
4. **Point the TRMNL X at it.** Open the device's Wi-Fi setup portal and set **Server** to
   `http://<your-HA-IP>:8099`. The device pairs; HA shows a "TRMNL paired" notification and
   `pairing_mode` turns itself off.
5. **After a device reset, an add-on reinstall or an HA restore**, turn `pairing_mode` on and
   restart the add-on, then wake the device with a tap. It reconnects by itself; no need to touch
   its setup portal. Outside pairing mode no device can pair, including yours.

## Options

| Option | Default | What it does |
|---|---|---|
| `access_token` | — | Long-lived token the add-on's browser uses to open your dashboard |
| `dashboard` | — | Dashboard URL path |
| `views` | all | View paths shown during the day, in order; empty = every view of the dashboard |
| `refresh_minutes` | 5 | How often the device wakes up |
| `rotate_minutes` | 0 | 0 = stay on a view until you tap; otherwise move to the next view after this many minutes |
| `pairing_mode` | on | Allow one device to pair; turns off after pairing |
| `theme` | — | HA theme to render with |
| `dark_mode` | off | Render the theme's dark mode |
| `render_seconds` | 60 | How often the add-on re-screenshots each view |
| `night_start` | 22:00 | Start of the night (HH:MM, your HA time zone); empty = no night mode |
| `night_end` | 06:00 | End of the night |
| `night_view` | — | The view shown at night, e.g. today's totals and tomorrow's forecast (it can also be one of the day views); empty = keep the current view |
| `refresh_minutes_charging` | 0 | How often the device wakes while on USB power; 0 = same as `refresh_minutes` |
| `low_battery_percent` | 15 | Below this charge the screen shows "Battery 12 % — please charge"; 0 = never |
| `show_updated` | off | Show "Updated HH:MM" in the bottom-right corner. The screen then redraws on every wake, which costs some battery |
| `updated_position` | bottom_right | Corner for the "Updated" label: `bottom_right`, `bottom_left`, `top_right`, `top_left` |
| `settle_seconds` | 1.5 | Wait after the page loads before the screenshot; raise it for cards that draw late |
| `view_entity` | — | A helper (e.g. `input_select.trmnl_view`) whose state, when it names a view, picks the view |
| `refresh_entity` | — | A helper (e.g. `input_number.trmnl_refresh`) whose number (> 0) sets the daytime refresh in minutes |
| `orientation` | landscape | How the screen hangs: `landscape`, `portrait`, or `_flipped` if the picture is upside down |
| `zoom` | auto | Enlarges the dashboard; 0 = automatic (2 on the X, so it is laid out like a 936×702 screen; 1 on 800×480 screens) |
| `screen` | auto | `auto` = what your device reports (TRMNL X, OG, BWRY, Frame); or `x`, `og`, `bwry`, `custom` |
| `custom_width` / `custom_height` | 800 / 480 | Only with `screen: custom` |
| `custom_palette` | gray4 | Only with `screen: custom`: `gray2`, `gray4`, `gray16`, `bwr`, `bwry`, `spectra6`. With `auto` the palette comes from the device (16 grays on the X) |
| `custom_max_kb` | 90 | Only with `screen: custom`: the largest image the device accepts (90 without PSRAM, 750 with) |

At night the device shows the night view (or the current one) with a footer "Sleeping until 06:00
· updated 22:00" and doesn't wake until morning, which saves battery. A tap still shows fresh values.

On the device, tap the right of the touch bar for the next view and the left for the previous one.

## Preview

Open **TRMNL** in Home Assistant's sidebar to see every view exactly as the device gets it.
**Render now** takes a fresh screenshot right away. From an automation, fire the event
`trmnl_render` (optionally with `view: <path>`) to do the same.

## Device sensors

Each time the device checks in, the add-on updates these entities (`<id>` is the device's
friendly id): `sensor.trmnl_<id>_battery`, `sensor.trmnl_<id>_battery_voltage`,
`binary_sensor.trmnl_<id>_charging`, `sensor.trmnl_<id>_wifi_signal`,
`sensor.trmnl_<id>_last_seen`, `sensor.trmnl_<id>_firmware`. Put the battery sensor on your
dashboard to see it on the screen. After an HA restart the add-on re-sends them within a minute.
Left and right taps fire a `trmnl_tap` event (`device`, `direction`, `view`) for automations.

## Designing for e-ink

The screen is 1872×1404 with 16 shades of gray; with the default `zoom` of 2, design for a
936×702 layout. Use a light theme with high contrast, large text
and few colors; colors become grays. A dedicated dashboard with a panel or grid view sized for
the screen works best.

## Troubleshooting

- **"Home Assistant login failed"** on the screen: the `access_token` is wrong or was revoked.
  Create a new one and restart the add-on.
- **"Waiting for Home Assistant…"**: the add-on hasn't rendered the view yet, or the dashboard
  has no views. To use HA's default dashboard, set `dashboard` to `lovelace`. Auto-generated
  dashboards have no views: take control of the dashboard (⋮ → Edit) first.
- **New or removed views** are picked up on the next render cycle (`render_seconds`).

## An e-ink theme

Set `theme: eink` after adding this to `configuration.yaml` (then restart Home Assistant or call
`frontend.reload_themes`). It only affects the screenshots. Leave `dark_mode` off: a mostly black
screen leaves more ghosting on e-ink.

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

## Verified with

TRMNL X with an unmodified firmware, Home Assistant OS (December 2026), default `zoom` 2 and the
e-ink theme above: HA's toolbar is fully hidden, text is readable, and grays render cleanly.
Device pairing, dashboard views and the battery entities work. Night mode is not yet checked on
the device.

## Development

**Releasing:** bump `version` in `config.yaml` and add a `## <version>` entry at the top of
`CHANGELOG.md` (HA shows it on the update screen), then push. GitHub runs the tests, checks the
changelog entry and publishes the images.

```
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
playwright install chromium
pytest                 # all tests
pytest -m "not browser"
```
