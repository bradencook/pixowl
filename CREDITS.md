# Credits

glowl stands on the shoulders of people who reverse-engineered these panels first.

## Libraries we depend on

- **[pypixelcolor](https://github.com/lucagoc/pypixelcolor)** by lucagoc (MIT) — Bluetooth
  transport, framing, text rendering. glowl uses it for every panel connection.

## Protocol references

- **[cagcoach/ha-ipixel-color](https://github.com/cagcoach/ha-ipixel-color)** — its protocol notes
  document program mode `0x8008` as a list of slots, which matches the playlist command glowl
  uses to rotate saved slots (`glowl/protocol.py`).

## Ideas and patterns

- **[ipixel-bridge](https://github.com/hmerrett/ipixel-bridge)** by hmerrett (MIT) — the idea of a
  simulated panel for developing and testing without hardware (`FakeDevice` in `glowl/device.py`).
- **ipixel-bridge** also inspired the optional bearer-token auth for exposing the local API on a
  network (`glowl/api.py`), and running as a systemd service (`glowl/servicemgr.py`).
