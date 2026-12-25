# iPixel 32x32 panel — what we learned (tested on hardware)

Device: Vaettlo 32x32 LED matrix, iPixel Color family (BLE name `LED_BLE_…`).
Library: pypixelcolor 0.5.0 (bleak). Everything below was verified on the real panel
unless marked *unverified*. Dates: Dec 2026.

## Transport

- BLE; connect ≈ 1.3 s. Throughput ≈ 7 KB/s the way pixowl sends now (a 120 KB GIF ≈ 17 s,
  13 KB ≈ 2 s); see "Upload speed" below.
- Every command is `[len u16 LE][cmd id][type id][payload…]` and the device ACKs it.
- On connect the library sends "get device info" `08 00 01 80 HH MM SS 00` — this **also sets
  the device clock** from the host's local time. So the time is right after any connect.
- The standalone `set_time` command is that same packet; the device replies with device info,
  not an ACK, so the library times out — but the time IS set. Don't treat that as failure.

## Upload speed (measured 2026-12-24, Pi Zero 2 W, BlueZ, bleak 3.1)

GIF data goes to characteristic `fa02` (properties: `write`, `write-without-response`) in 12 KB
blocks; the panel ACKs each block on `fa03` and checks a CRC32 over the whole file.

| How the 12 KB blocks are written | Speed |
|---|---|
| 244-byte writes, each waiting for a reply (pypixelcolor's default) | 4.7 KB/s |
| 244-byte writes without a reply | 7.1 KB/s |
| 500- or 514-byte writes without a reply (the link's MTU is 517) | 7.6–7.7 KB/s |

- **pixowl sends GIF data without the per-write reply** (`BleDevice.send_gif`), 244 bytes at a
  time. Every block was still ACKed and every upload displayed (13–55 KB test GIFs). Bigger
  writes gain only 8% more and depend on the host's MTU handling, so they aren't used. If a
  send without replies fails and the same send with replies then works, pixowl stops using the
  fast way for that run. *Unverified on macOS.*
- Only 0.5 s of a 7.6 s upload is spent in the writes themselves; the rest is the radio and the
  panel. There is no data length extension (27-byte link-layer packets).
- **The connection interval is not a lever.** The Pi connects at 15 ms (the panel's own
  preference, 7.5–15 ms). Forcing 7.5 ms or 11.25 ms with `hcitool lecup` dropped throughput to
  3.2 and 2.2 KB/s; 30 ms and 50 ms made blocks time out. Leave it alone.
- `ae01`/`ae02` are the chip maker's firmware-update service (JieLi RCSP, per x1watt/ipixel and
  pypixelcolor issue #98). **Never write to them**: this board has no way to recover from a bad
  update. *Not tested, on purpose.*
- So the way to make things faster is to send fewer bytes: see "Playlist repeats".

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
- **Playlist repeats (verified 2026-12-24 on the Pi's panel, owner watching):** a playlist may
  list the same slot several times, and the panel plays that slot once per listing before moving
  on. Two 6 s GIFs (a bar crossing once per loop) in slots 28 and 29: `playlist [28, 28, 28, 29]`
  showed three crossings of the first, then one of the second, and kept cycling; `[28, 29, 29,
  29, 29]` showed one, then four. So pixowl saves **one loop** per animation and gives it a
  ~30 s turn by repeating its slot in the playlist, instead of writing 30 s of copies into the
  file.
- **Short GIFs are replayed by the panel (verified 2026-12-24, owner watching):** two 2 s GIFs
  in `playlist [28, 29]` each crossed three times (≈ 6 s) before the other took over. So an
  entry lasts for whole loops until about 5 s have passed, and a short loop never needs to be
  written out more than once (`MIN_PLAY_SECS` in `render/gallery.py` is only used to count how
  long an entry lasts). *Unverified:* the exact threshold; 5 s is from the owl's 5.1 s loop
  playing once per entry.
- **Result on the Pi (2026-12-24):** putting up Plasma + Starfield took 58.7 s before (289 KB,
  30 s of copies each, a reply per write) and 8 s after (58 KB, one loop each, no per-write
  replies).
  The longest playlist verified is 30 entries, so pixowl keeps to that (`PLAYLIST_MAX_ENTRIES`)
  and shortens turns when there are many animations. *Unverified:* longer playlists.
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
- **Deleting slots (verified 2026-12-24 on the Pi's panel):** with the owl playing, deleting a filled
  slot (1), the same slot again (now empty), and slots 28 and 29 were each ACKed in ≈ 100 ms, and the
  panel still answered afterwards. So clearing all of 1–29 is safe and takes ≈ 3 s.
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
- Dwell per playlist entry = the GIF's total play time (a GIF under ≈ 5 s is replayed, see above). GIF loop
  count is ignored. To hold an item ~30 s, list its slot several times ("Playlist repeats").
- Frame cap: keep ≤ 180 frames per slot (240 failed once, but that was before the playlist fix).

## From other projects' notes (not yet tried on our panel)

Read 2026-12-24 in x1watt/ipixel, Almo7aya/openipixelcolor, sphings79/ha-ble-led-pixel-display
and DonKracho's ESPHome component. Treat each as a lead to test, not a fact:

- The phone app writes 509-byte pieces without replies in the same 12 KB blocks, with no
  compression or other channel. Our measurements agree: ≈ 7.7 KB/s is the ceiling for saved GIFs.
- A raw full-frame command (type `0x0000`, 3072 bytes of RGB for 32x32, sent in DIY mode, no
  flash write) could show a single still in about half a second. A candidate for short-lived
  screens; not for animations.
- After a live (slot 0) send the playlist is said to be halted and a playlist command ACKed but
  ignored until DIY mode is switched off (`05 00 04 01 00`). That would explain "Seen 2026-12-18"
  and "Unexplained, under watch" above.
- `04 00 05 80` is said to return the firmware version without showing anything: a candidate
  for a link check that needs no readable characteristic.
- No command is known to set what the panel shows at power-up, and none sets a per-slot time.
- Bad slot data, or deleting slots during an upload, can leave these panels boot-looping, with
  no documented recovery. pixowl sends one operation at a time (`SerialDevice`) for this reason.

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
- **Measured 2026-12-24 (Pi Zero 2 W, browser over Wi-Fi), snake in the web app at 6-6.5 moves/s
  (≈ 155 ms a move).** Fewer dots per move is what makes it smooth:
  - Scores on the panel and a lighter head (3 dots a move, more when the score changed): updates took
    103 ms (median), 90% under 277 ms, worst 335 ms. It looked jumpy whenever the score changed.
  - No scores and a one-colour snake (2 dots a move, also when eating): 71 ms (median), 90% under
    89 ms, worst 113 ms, so every update finished before the next move.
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
  size), so after a drop pixowl marks both unknown and forgets `off`. Since 2026-12-24 it then
  keeps trying to reconnect (backing off to once a minute) and redraws the current screen when
  the panel answers, because an unplugged panel comes back on playing every saved slot (see
  "Power-up" above) and would otherwise stay that way until someone changed the screen.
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
