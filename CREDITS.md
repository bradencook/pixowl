# Credits

pixowl stands on the shoulders of people who reverse-engineered these panels first.

## Libraries we depend on

- **[pypixelcolor](https://github.com/lucagoc/pypixelcolor)** by lucagoc (MIT): Bluetooth
  transport, framing, text rendering. pixowl uses it for every panel connection.

- **[Preact](https://preactjs.com)** by Jason Miller (MIT) and **[htm](https://github.com/developit/htm)**
  (Apache-2.0): the web app's screens, vendored unchanged as `pixowl/web/app/vendor/preact-htm.js`
  (htm's `preact/standalone` build); their license texts are in `vendor/LICENSES.txt`.

- **[Tailwind CSS](https://tailwindcss.com)** by Tailwind Labs (MIT) and **[daisyUI](https://daisyui.com)**
  by Pouya Saadeghi (MIT): the web app's styling and components. `pixowl/web/app/style.css` is
  built from them by `scripts/build-web-css.sh`, which downloads pinned releases (Tailwind's
  standalone CLI and `daisyui.mjs`); nothing of theirs is checked in except that built file.
- **[Heroicons](https://heroicons.com)** by Tailwind Labs (MIT): the web app's icons (v2.2.0,
  24px outline), copied as SVG paths into `pixowl/web/app/app.js`.

## Protocol references

- **[Almo7aya/openipixelcolor](https://github.com/Almo7aya/openipixelcolor)** (GPL-2.0):
  its `docs/PROTOCOL.md` is the most complete written description of the protocol. pixowl
  uses it as a reference only (no code copied); facts were re-verified on stock firmware
  (`docs/DEVICE_NOTES.md`).
- **[cagcoach/ha-ipixel-color](https://github.com/cagcoach/ha-ipixel-color)**: its protocol notes
  document program mode `0x8008` as a list of slots, which matches the playlist command pixowl
  uses to rotate saved slots (`pixowl/protocol.py`).

## Ideas and patterns

- **[ipixel-bridge](https://github.com/hmerrett/ipixel-bridge)** by hmerrett (MIT): the idea of a
  simulated panel for developing and testing without hardware (`FakeDevice` in `pixowl/device.py`)
  and running as a systemd service (`pixowl/servicemgr.py`).
- **[x1watt/ipixel](https://github.com/x1watt/ipixel)** (protocol notes only, no code): its
  write-up of the phone app's transfer (writes without a reply per chunk, flow-controlled by the
  per-block ACK) pointed at the faster GIF send in `BleDevice.send_gif`, which we then measured
  on our own panel (`docs/DEVICE_NOTES.md` "Transport").
- **[sphings79/ha-ble-led-pixel-display](https://github.com/sphings79/ha-ble-led-pixel-display)**
  (GPL-3.0): ideas only (screen layouts, icon use). None of its code or bundled art is used.

## Art

The owl, all built-in animations, the 5x7 message font and the web app's GIF decoder are original
to pixowl. The owl's head turn was loosely
inspired by the classic "owl rotating its head" motion; no frames were traced or copied.
