# iPixel 32x32 panel — what we learned (tested on hardware)

Device: Vaettlo 32x32 LED matrix, iPixel Color family (BLE name `LED_BLE_…`).
Library: pypixelcolor 0.5.0 (bleak). Everything below was verified on the real panel
unless marked *unverified*. Dates: Dec 2026.

## Transport

- BLE; connect ≈ 1.3 s. Throughput ≈ 4.5–7 KB/s (a 120 KB GIF ≈ 17 s, 13 KB ≈ 2 s).
- Every command is `[len u16 LE][cmd id][type id][payload…]` and the device ACKs it.
- On connect the library sends "get device info" `08 00 01 80 HH MM SS 00` — this **also sets
  the device clock** from the host's local time. So the time is right after any connect.
- The standalone `set_time` command is that same packet; the device replies with device info,
  not an ACK, so the library times out — but the time IS set. Don't treat that as failure.

## Commands that work

| What | Bytes / call | Notes |
|---|---|---|
| Show image/GIF | `send_image` / raw plan `_build_send_plan(data, True, save_slot=n)` | slot 0 = live, 1..N = saved. Uploading a slot displays it immediately. |
| **Playlist** | `08 80 <count u16 LE> <slot> <slot> …` (len = 6 + count) | Device cycles those saved slots by itself, each held for its GIF's full play time. Survives disconnect, but **not** unplug/replug (see "Power-up"). pypixelcolor's `show_slot(n)` is this with one slot. |
| Delete slot | `07 00 02 01 01 00 <n>` | |
| Clock | `0B 00 06 01 style h24 show_date YY MM DD DOW` | styles 0–8 built in; device keeps time itself |
| Text | `send_text` | colours, rainbow 1–9, animations |
| Brightness | `set_brightness 0-100` | 1 is usable in a dark room |
| Power | `set_power on/off` | off = dark, nothing lost |
| Orientation, fun mode/pixels | work | |
| Schedule on/off | `set_schedule` (`11 80 …`) | *unverified* |

Never ACK on this firmware (avoid): scoreboard, stopwatch/timer, rhythm modes.

## Slot / gallery behaviour

- Storage: 30 slots / 3.5 MB accepted, **kept, and played back** via a 30-slot playlist.
  **There are exactly 30 slots (1–30).** Verified 2026-12-07: a GIF sent to slot 31 is
  accepted without error but never shows; a playlist of `[31]` leaves the previous screen up.
  The same GIF in slot 30 plays fine. The slot index is one byte, but the firmware ignores
  anything above 30. pixowl: gallery 1–29, owl in 30.
  Total storage ceiling beyond 3.5 MB not tested on purpose (unknown full-memory behaviour;
  bad slot data once bootlooped the panel).
- **Verified 2026-12-07:** saved slots survive power cycles; `playlist [30]` on a fresh
  connection plays slot 30.
- **Corrected 2026-12-07:** an earlier note here said opening a BLE connection changes nothing
  on screen. The owner sees the panel show a **Bluetooth logo every time it reconnects**. So
  pixowl should hold one connection rather than connect per command: dropping and reconnecting
  between commands would flash the logo each time.
- **Verified 2026-12-08: the "get device info" request (`08 00 01 80 …`) is what shows the
  Bluetooth logo**, even on a link that's already up. Afterwards the panel goes back to its saved
  mode (the playlist or built-in clock), dropping whatever was live. pypixelcolor sends it on every
  connect, which is likely why each reconnect shows the logo. Never send it to check the link.
- **Verified 2026-12-08: re-sending `set_brightness` at the same level also blinks the logo**
  (but keeps what's showing). So a link check must not send commands at all; pixowl's reads a
  GATT characteristic instead (*unverified that it's invisible, or that one is readable*).
  (A "slots stopped persisting" theory from the same day was wrong and is retracted.)
- **Verified 2026-12-07: playlists can skip slots.** `playlist [1, 30]` alternated between
  slot 1 and slot 30 and never showed slots 2–7, which held other images. So the gallery can
  keep gaps: removing an image deletes its slot and replays the rest, with no re-uploads.
- **Built-in clock mode is stored on the panel.** Set it once and it stays through reconnects;
  a power cycle drops it (see "Power-up" below).
- **Power-up (verified 2026-12-18, retracts "a power cycle returns the panel to its saved
  playlist"):** after unplug/replug the panel plays **every saved slot in turn**, whatever
  playlist was last sent, until a controller connects. Tested twice on the Pi: `playlist [30]`
  then a live slot-0 clock GIF, and later `playlist [30]` alone; both times the replugged
  panel cycled all saved slots, then showed the Bluetooth logo when pixowl connected, then the
  owl pixowl sent. No setting to change this is known. So **what the panel shows on its own
  after a power cut is decided only by which slots hold something**: keep a slot only if it's
  fine to show at power-up.
- **Seen 2026-12-18:** while pixowl's 30-minute live clock GIF was playing, `playlist [30]`
  (logged as sent) did not change the screen; the clock stayed. Fits the theory below that the
  panel finishes the current GIF before acting on a mode change; a 30-minute GIF makes that wait
  30 minutes. *Unverified* whether it would have switched at the end.
- **Unexplained, under watch:** in quick command sequences (clock mode → playlist within
  ~6 s, or playlist A → playlist B within ~12 s) the panel sometimes ended on the built-in
  clock, and once a clock command never showed at all. Best theory: the panel finishes the
  current GIF's loop before acting on a mode change, so rapid commands race. pixowl sends
  one mode change per screen change, so this shouldn't bite in normal use.
- Still true: **never write to a slot above 30**; it's accepted and silently ignored.
- **Do not start rotation with `show_slot(<empty slot>)`.** It only rotates via a firmware
  fallback and often parks on one slot forever. This caused every "stuck on X" bug; content,
  frame count, frame timing, slot position, last-uploaded slot, deletes and power cycles were
  all ruled out. Always send an explicit playlist.
- Dwell per slot = the GIF's total play time (≈ 5 s default for short ones). GIF loop count is
  ignored. To hold an item ~30 s, repeat/stretch frames to 30 s.
- Frame cap: keep ≤ 180 frames per slot (240 failed once, but that was before the playlist fix).

## Live drawing ("fun mode")

- **Measured 2026-12-07** (Mac, stock firmware): `set_fun_mode(True)` (`05 00 04 01 01`) puts
  the panel into a per-pixel drawing mode. `set_pixel` (`0A 00 05 01 00 R G B X Y`) needs no
  ACK; each write took ≈ 27 ms on the sending side, so ≈ 33 pixels/s at most. Lines drawn at
  5, 10, 20 and 33 px/s showed no gaps, and a 4-pixel snake at 10 moves/s (2 pixels per
  move) looked smooth.
- Leaving fun mode (`set_fun_mode(False)`) returns the panel to its saved playlist (it showed
  the owl).
- **One command per BLE write (verified 2026-12-07).** Packing several `set_pixel` commands
  into one write sends much faster (32 in one write took 54 ms), but the panel draws only the
  first command of each write and drops the rest. So ≈ 27 ms per pixel is the real ceiling;
  send changed pixels only, game pixels first.
- For comparison, a full-frame update as a ~125 B GIF takes ≈ 225 ms with ACKs (≈ 4.5/s):
  fine for animations, too slow for games.

## GIF encoding that works well

- 32x32, shared global palette, no dithering, disposal 1. Pillow merges identical frames — to
  hold a still for N s, alternate an invisible palette-mirror pixel (`pixowl.render.gif.encode_hold`).
- Background knockout: flood-fill the dominant border colour; also remove enclosed pockets of
  it unless it's near-white (keeps Snoopy's white body).
- The library's own `send_image` re-encodes GIFs per-frame (~4x bigger); send raw bytes instead.

## Custom clock face

The panel can't run time for a GIF, so render the next 30 min as one GIF (one frame per 10 s,
first frame stretched to the next 10-s boundary, ≈ 13 KB) and re-send every 10 min. Fall back
to a built-in face before disconnecting for good.

## Host-side (macOS) notes

- Only one app can hold the panel's Bluetooth link. A second process (e.g. an old daemon
  started by another Claude session's hooks) makes every connect fail with no clear error.
- **Seen 2026-12-08:** the BLE link can drop on its own overnight (Mac asleep). pypixelcolor's
  session notices (`is_connected` goes false); pixowl used to keep calling itself connected
  until the next command failed as "panel not reachable". `BleDevice.connected` now follows the
  session. The panel can't report its power state or what it shows (device info is only type and
  size), so after a drop pixowl marks both unknown, forgets `off`, and re-sends nothing; it
  reconnects only for the next new screen or command. An unplugged panel comes back on, playing
  every saved slot (see "Power-up" above).
- A launchd user agent (`pixowl service install`) can use Bluetooth: verified 2026-12-07,
  service started by `launchctl kickstart` connected to the panel.
- BLE permission belongs to the app that starts the service (the terminal, or launchd for a login service — see the hardware checklist).
- Ambient light: `/usr/libexec/corebrightnessdiag status-info` → `AggregatedLux`.
- Keep-awake while working: `caffeinate -s -w <pid>` (AC only; doesn't stop manual sleep).
- Claude Code `/color` is readable from the transcript (`agent-color`) but cannot be set by hooks.

## Host-side (Raspberry Pi / Linux) notes

Verified 2026-12-14 on a Pi Zero 2 W, Raspberry Pi OS (Debian 13 trixie), Python 3.13, BlueZ:

- **A fresh Pi OS ships with Bluetooth soft-blocked** (`bluetoothctl show` → `PowerState:
  off-blocked`; bleak says "No powered Bluetooth adapters found"). `sudo rfkill unblock bluetooth`
  fixes it, and systemd-rfkill keeps it unblocked across reboots.
- **A killed pixowl leaves BlueZ holding the panel's only link.** `systemctl --user restart`
  sends SIGTERM; the service had no handler, died without disconnecting, and `bluetoothctl info`
  kept saying `Connected: yes` with nobody owning it. Every new connect then timed out (20 s)
  until `bluetoothctl disconnect`, after which it connected in 1.3 s. Fixed twice over: SIGTERM
  and SIGINT now stop the service normally (it disconnects on the way out), and `BleDevice`
  drops such a stale BlueZ link before connecting. After the fix, a restart and a `kill -9`
  both came back connected on their own within about 35 s.
- The service uses about 50 MB of RAM. Start at boot (not just at login) needs
  `sudo loginctl enable-linger <user>` for the systemd user unit; verified by rebooting.
- The first 8 s scan in `pixowl setup` once found nothing right after Bluetooth was unblocked;
  the next scan found the panel. (Not seen since.)
- **Serving the web app on port 80** (so it's just `http://pixowl.local/`): a user service can't
  bind ports below 1024 by default. `echo net.ipv4.ip_unprivileged_port_start=80 | sudo tee
  /etc/sysctl.d/90-pixowl-port80.conf && sudo sysctl --system`, then `port = 80` under `[api]`.
