# TRMNL Local

Shows a Home Assistant dashboard on a TRMNL X without TRMNL's cloud. The add-on screenshots
your dashboard's views and serves them to the device on your network. Nothing leaves your LAN.

## Setup

1. **Install the add-on.** Copy this `trmnl_local` folder to `/addons/` on your HA machine
   (for example with the Samba or SSH add-on). In HA go to Settings → Add-ons → Add-on store,
   open the ⋮ menu → Check for updates, then install **TRMNL Local** under "Local add-ons".
2. **Create a token.** Click your profile (bottom left) → Security → Long-lived access tokens →
   Create token. Paste it into the add-on's `access_token` option.
3. **Pick a dashboard.** Set `dashboard` to the dashboard's URL path (the part after the host,
   e.g. `trmnl` for `http://homeassistant.local:8123/trmnl/0`). Start the add-on.
4. **Point the TRMNL X at it.** Open the device's Wi-Fi setup portal and set **Server** to
   `http://<your-HA-IP>:8099`. The device pairs; HA shows a "TRMNL paired" notification and
   `pairing_mode` turns itself off.
5. **After a device reset**, turn `pairing_mode` on and restart the add-on, then let the device
   connect again. Outside pairing mode no device can pair, including yours.

## Options

| Option | Default | What it does |
|---|---|---|
| `access_token` | — | Long-lived token the add-on's browser uses to open your dashboard |
| `dashboard` | — | Dashboard URL path |
| `views` | all | View paths to show, in order; empty = every view of the dashboard |
| `refresh_minutes` | 5 | How often the device wakes up |
| `rotate_minutes` | 0 | 0 = stay on a view until you tap; otherwise move to the next view after this many minutes |
| `pairing_mode` | on | Allow one device to pair; turns off after pairing |
| `theme` | — | HA theme to render with |
| `dark_mode` | off | Render the theme's dark mode |
| `render_seconds` | 60 | How often the add-on re-screenshots each view |

On the device, tap the right of the touch bar for the next view and the left for the previous one.

## Device sensors

Each time the device checks in, the add-on updates these entities (`<id>` is the device's
friendly id): `sensor.trmnl_<id>_battery`, `sensor.trmnl_<id>_battery_voltage`,
`binary_sensor.trmnl_<id>_charging`, `sensor.trmnl_<id>_wifi_signal`,
`sensor.trmnl_<id>_last_seen`, `sensor.trmnl_<id>_firmware`. Put the battery sensor on your
dashboard to see it on the screen. These entities disappear after an HA restart until the device
next checks in.

## Designing for e-ink

The screen is 1872×1404 with 16 shades of gray. Use a light theme with high contrast, large text
and few colors; colors become grays. A dedicated dashboard with a panel or grid view sized for
the screen works best.

## Development

```
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
playwright install chromium
pytest                 # all tests
pytest -m "not browser"
```
