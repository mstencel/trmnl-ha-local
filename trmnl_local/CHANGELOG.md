# Changelog

## 0.10.0

- `views` are the views shown during the day, exactly as listed (or all views of the dashboard),
  and `night_view` is the view shown at night. The night view is no longer left out of the day
  views: if it is one of them, you can flip to it by day too. To keep it for nights only, list
  `views` without it.

## 0.9.1

- The options for custom screens are now named `custom_width`, `custom_height`, `custom_palette`
  and `custom_max_kb`, to make clear they apply only with `screen: custom`. With `screen: auto`
  your device decides (16 grays on the TRMNL X). If you had set the old ones, set them again.

## 0.9.0

- Other screens: the add-on now makes images for the TRMNL OG (800×480, 4 grays), the TRMNL BWRY
  (black, white, yellow, red) and the TRMNL Frame (Spectra 6 colors). New option `screen`, default
  `auto`: it uses what your device reports, and re-renders when a device with another screen
  pairs. Fixed `x`, `og`, `bwry`, or `custom` with its own size, palette and size limit.
- Color screens keep your dashboard's colors: images are dithered to the panel's exact colors.
- `zoom` is automatic by default (2 on the X, 1 on 800×480 screens); a value you set is kept.
- The log warns when a fixed `screen` doesn't match what the device reports.
- Not yet tested on a real OG, BWRY or Frame.

## 0.8.0

- New option `updated_position`: put the "Updated HH:MM" label in any corner, so it doesn't cover
  a value on your dashboard. Corners follow the orientation (top left is top left on the wall).

## 0.7.2

- The preview shows portrait views in the right proportions (they were squashed).
- The preview no longer reloads itself every few seconds while background screenshots run; it
  only waits for renders you asked for with the Render buttons. Images are cached by the browser.

## 0.7.1

- With `render_seconds` above 5 minutes, screenshots now resume early enough that the morning
  wake gets fresh images, not the ones from the night before.
- "Last seen" is recorded once per check-in (it was recorded twice).
- The preview's device table shows the view the device was actually sent.
- Preview images work for view paths with special characters.
- Other menu actions on the device (Identify, Send to Me, …) no longer move to the next view.
- A damaged device file no longer stops the add-on: it is kept aside as `devices.json.corrupt`
  and the add-on starts without paired devices. Files from newer versions load too.
- While Home Assistant can't be reached, the log warns once instead of every minute.

## 0.7.0

- **Render now** buttons in the TRMNL sidebar (per view, and for all views). The page shows
  "Rendering…" and refreshes itself until the new screenshot is there.
- Automations can fire the event `trmnl_render` (optionally with `view: <path>`) to take a fresh
  screenshot right after a value changes. The device gets it at its next wake or tap.

## 0.6.0

- New option `orientation`: hang the screen in portrait, or upside down. The dashboard is laid
  out to match, and the preview shows it the way it hangs.
- The device never waits long: reading the view and refresh helpers is limited to 2 seconds, and a
  screenshot taken for a tap at night to 8 seconds (the last image is sent instead). Before, a
  slow Home Assistant could make the device retry, and each retry skipped a view.
- Taps are recognized correctly after `refresh_entity` changes the refresh interval.
- A refresh helper set to an absurd value (like `inf`) no longer breaks every check-in.
- README: the "device goes quiet" alert no longer fires every night.

## 0.5.0

- **Preview page** in Home Assistant's sidebar ("TRMNL"): every view exactly as the device gets
  it, when it was rendered, how long it took, the last error, and your devices.
- The device's entities come back within a minute after Home Assistant restarts, with the real
  "last seen" time.
- No screenshots at night while the device sleeps (they resume 5 minutes before morning); a tap
  at night takes a fresh one.
- New option `settle_seconds`: wait longer before the screenshot for cards that draw late.
- New option `view_entity`: let a helper (e.g. an `input_select`) pick the view, for automations.
- New option `refresh_entity`: let a helper (e.g. an `input_number`) set the refresh interval.
- Left and right taps fire a `trmnl_tap` event for automations.

## 0.4.0

- New option `refresh_minutes_charging`: update more often while the device is on USB power.
- New option `low_battery_percent` (default 15 %): the screen asks to be charged when the battery
  runs low.
- New option `show_updated`: show "Updated HH:MM" in the bottom-right corner.
- Every option now has a name and description in the Configuration tab.
- The add-on stops and restarts at once, and leftover browser processes are cleaned up.
- Text on the add-on's own screens uses a proper font.

## 0.3.0

- Installs and updates download a ready-made image instead of building on your machine, which
  takes a minute instead of 5–15 minutes on a Raspberry Pi.

## 0.2.0

- A device that was paired before (add-on reinstalled, HA restored) reconnects by itself while
  pairing mode is on, without going through the device's setup portal.
- The `dashboard` option also accepts a pasted address like `http://ha:8123/my-dashboard`.
- Night mode: `night_start`, `night_end` and an optional `night_view`. The device sleeps through
  the night and shows "Sleeping until 06:00 · updated 22:04".
- The log names each view as it is rendered, and says why reading the dashboard failed.

## 0.1.0

- First release: shows a Home Assistant dashboard on a TRMNL X, fully local.
- Right and left taps on the touch bar move between the dashboard's views.
- The device's battery, charging state, Wi-Fi signal and firmware appear as HA entities.
- `zoom` option for readable text, HA's default dashboard (`lovelace`) supported, a clear message
  when the access token is wrong.
