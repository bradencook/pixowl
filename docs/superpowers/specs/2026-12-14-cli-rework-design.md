# CLI rework: one way to show things, one collection, drive a Pi from the Mac

## Why

A fresh look at the CLI (Braden, 2026-12-14) found four ways to put something on the panel
(quick commands, `mode KIND`, `--secs 0`, `unpin`) and three collections (the panel gallery with
slot numbers, the computer-rotated playlist, and the web app's library). "The clock doesn't stay on
the style I pick" was a symptom: `clock --style 8` was a few-second preview over a pinned clock.
The panel now also lives on a Raspberry Pi, so the Mac's CLI has to reach it over the network.

## Decided with Braden

1. **Showing something makes it stay.** `--for SECS` makes it temporary. `mode` and `unpin` go;
   `pixowl auto` goes back to normal.
2. **One collection: the library** the web app uses. `add`, `list`, `remove`, and `show NAME…`
   (several take turns). Gallery, playlist and slot numbers leave the CLI and the API; slots stay
   an internal cache.
3. **The CLI can drive a remote pixowl** (`pixowl connect LINK`), and `pixowl web on|off` opens the
   web app to the network without hand-editing config.
- Nobody else uses the CLI yet: breaking changes are fine.

## Approaches

| | Trade-off |
|---|---|
| **CLI does the image work, sends 32x32 frames (chosen)** | Same upload as the web app (PNG strip + delays), so it works the same against a Pi; a file path never crosses the network. |
| Send the original file to the service | Bigger uploads over Wi-Fi, and the Pi Zero does the resizing. |
| Keep paths for local, uploads for remote | Two code paths for one verb. |

## Design

### Verbs

```
setup | status | connect [LINK|--local] | web [on|off]
say TEXT [--fit] [--color] [--rainbow] [--anim] [--speed] [--bg] [--for S]
emoji E [--for S]
show THING… [--knockout] [--fit] [--for S]     THING = saved name, built-in (owl, clock, fire…), or image files/folders
clock [--style 0-8|custom] [--for S]           the style also becomes the default face
auto
add FILES… [--name N] [--knockout] [--fit]
list
remove THING…
idle [owl|clock] [--after MIN]
brightness | on | off | preview | service …
```

- `show FILE` saves the file to the library first (the same picture again is found, not saved
  twice), then shows it. Several things take turns (up to 29); `--for` takes one thing.
- Names match case-insensitively: an exact name first, then a unique start of a name.
- `clock --style N` (pinned) saves N as the default face, so the clock everywhere (pinned, idle,
  the web app's Clock) uses it. `clock-style` goes.
- `effect` and `owl` go: they are built-ins, so `show fire` and `show owl`.

### Service and API

- Pinned kinds: auto, clock, owl, say, emoji, effect, message, library. Gone: gallery, playlist, show.
- Overlay ops: say, emoji, effect, clock, message, and new `item` (`{id}`: a saved thing for a few
  seconds). Gone: show (a path).
- Idle screens: owl, clock. A config still saying `gallery` shows the owl.
- Gone from the API: `/v1/gallery`, `/v1/gallery/remove`, path and upload fields on `/v1/mode` and
  `/v1/overlay`. `/v1/clock-style` stays (the CLI uses it for `clock --style`).
- The library remembers a fingerprint of each picture and returns the existing item for a repeat.

### Remote

- `[remote] url`, `key` in the config. When set, every display command goes there and no local
  service is started. `setup`, `service`, `web on|off` and add-on commands stay local.
- `pixowl connect http://pixowl.local:7695/#key=…` (the link `pixowl web` prints) checks the link
  answers, then saves it. `pixowl connect --local` forgets it.
- `pixowl status` says which pixowl it's talking to.

### `web on|off`

Sets `[api] host` to `0.0.0.0` (making a key if there is none) or back to `127.0.0.1`, restarts the
service (through launchd/systemd when installed), and prints the link.

## Left to the builder

Help text and wording, test layout.
