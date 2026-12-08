# pixowl CLI reference

Every command talks to the pixowl service on `127.0.0.1:7695` and starts it if it isn't
running. Colours are hex without `#` (`ff8800`).

## Getting connected

| Command | What it does |
|---|---|
| `pixowl setup` | Scan for panels (`LED_BLE_…`), pick one, save it, restart the service, say hello. |
| `pixowl status [--json]` | Connected or not, what's on screen, pinned mode, idle, brightness, add-ons, warnings. It asks the panel whether the link works right now (without connecting). After the Bluetooth link drops, it says when, and that what's on screen is unknown until pixowl sends something new. |

## Quick moments (play for `--secs`, then the panel goes back)

Add `--secs 0` to any of these to keep it up until something else is pinned (same as `pixowl mode …`).
Every command explains its options, names and defaults: `pixowl COMMAND --help`.

| Command | Notes |
|---|---|
| `pixowl say TEXT [--color HEX] [--rainbow 1-9] [--anim A] [--speed N] [--bg HEX] [--secs N]` | `--anim`: `scroll_left`, `static`, `blink`, `fade`, `snowflake`, `scroll_up`. |
| `pixowl say TEXT --fit [--color HEX] [--rainbow N] [--secs N]` | pixowl draws it to sit still: the biggest of three fonts whose word-wrapped lines fit (4 letters × 3 lines, 5 × 4, or 8 × 5), centred, in capitals. Scrolls if it can't fit. At most 40 characters; any `--rainbow` means rainbow letters. Same drawing as the web app's preview. |
| `pixowl emoji E [--secs N]` | One emoji, drawn by the panel. |
| `pixowl show FILE [--fit] [--knockout] [--secs N]` | PNG/JPEG/GIF/WebP. `--fit` letterboxes instead of cropping; `--knockout` blacks out a solid background. |
| `pixowl effect NAME [--secs N]` | `plasma`, `fire`, `matrix`, `starfield`, `confetti`, `life`, `spark`. |
| `pixowl clock [--style 0-8\|custom] [--secs N]` | |

## Pinning (stays until you change it)

`pixowl mode` with no arguments prints the pinned mode.

| Command | Notes |
|---|---|
| `pixowl mode owl` | The owl, right now. |
| `pixowl unpin` (= `pixowl mode auto`) | Back to the default: add-on screens (e.g. Claude sessions) when active, the idle screen otherwise. Nothing is pinned by default. |
| `pixowl mode clock [--style 0-8\|custom]` | |
| `pixowl mode show FILE [--fit] [--knockout]` | The file is copied, so moving the original is fine. |
| `pixowl mode gallery FILES/DIRS… [--every S] [--shuffle] [--knockout] [--fit] [--tempo T] [--add]` | Up to 29 items, saved **on the panel**. Keeps rotating with the computer asleep or the panel unplugged. Only changed items are re-uploaded (uploads run about 5 KB/s). `--tempo 0.6` slows animations; `--add` appends. With no files, plays the gallery already on the panel without uploading anything. |
| `pixowl mode playlist FILES/DIRS… [--every S] [--shuffle]` | Any number of items, rotated by the computer (needs it awake). |
| `pixowl mode effect NAME` | |
| `pixowl mode say TEXT [--color …]` | |
| `pixowl mode emoji E` | |

Attention layers (e.g. a Claude session that needs you) still break through a pinned mode.

## The gallery (saved on the panel)

| Command | Notes |
|---|---|
| `pixowl gallery` | List what's in each slot. Images saved by an older pixowl show as `(unknown file)`. |
| `pixowl gallery play` | Show the gallery (same as `pixowl mode gallery`). |
| `pixowl gallery add FILES/DIRS… [--every S] [--knockout] [--fit] [--tempo T]` | Upload into free slots, filling gaps first. The others stay as they are. |
| `pixowl gallery remove SLOT…` | Delete images by slot number. Nothing else moves or re-uploads. |

`pixowl mode gallery FILES/DIRS…` replaces the whole gallery.

## The web app

| Command | Notes |
|---|---|
| `pixowl web` | Prints the web app's link. With the API on loopback only this computer can open it; on a network (`[api] host = "0.0.0.0"` plus `token`) the link carries `#key=…`, which the browser remembers. |

## Fallback and appearance

| Command | Notes |
|---|---|
| `pixowl idle [owl\|clock\|gallery] [--after MIN]` | The fallback: what the panel shows once no add-on screen (e.g. a Claude session) has had activity for `--after` minutes, or right away when there are none (default 10, `0` = right away; stored as `display.idle_after_min`). `gallery` needs a gallery to have been saved; otherwise the clock shows. |
| `pixowl clock-style [0-8\|custom]` | Default face for clocks. `custom` is pixowl's own face, re-sent every 10 minutes. |
| `pixowl brightness [0-100\|auto\|manual]` | `auto` needs a brightness add-on (e.g. `macos_light`). |
| `pixowl on` / `pixowl off` | LEDs on/off. Off stays off (add-ons and idle screens won't wake it, and it survives a restart) until `pixowl on` or a display command you run. Nothing is lost. If the Bluetooth link drops (say the panel was unplugged, which turns it back on), pixowl forgets "off" rather than guess. |
| `pixowl preview owl\|clock\|EFFECT OUT.png` | Render a contact sheet without a panel. |

## Claude Code add-on

| Command | Notes |
|---|---|
| `pixowl claude` | Show your sessions: starts the service if needed, unpins (back to auto) and lists each session with what the panel shows for it. |
| `pixowl claude status` | List the sessions without changing the panel. |
| `pixowl claude hide WHO…` | Take sessions off the panel, by colour or name, until they do something new or need you. Claude Code's warm spare processes show only once you type in one. When Claude Code moves a conversation to a new session, the old tile goes away and the new one keeps its colour and name. A conversation Claude Code keeps running in its background daemon shows only while the window you moved it from is open. |
| `pixowl claude install` / `uninstall` | Add or remove the Claude Code hooks and the `/pixowl` skill. |

With no add-on screens (no sessions, or the add-on not installed), auto mode goes straight to the idle screen.

## The service

| Command | Notes |
|---|---|
| `pixowl service run` | Run in the foreground (what the login service runs). |
| `pixowl service install` / `uninstall` | Start at login (launchd on macOS, systemd user unit on Linux). |
| `pixowl service status` / `logs` | |
| `pixowl service pause` / `resume` | Release Bluetooth so the phone app can connect, then take it back. |
| `pixowl service stop` | |

## Config

`~/.config/pixowl/config.toml` (or `$XDG_CONFIG_HOME/pixowl/config.toml`). The CLI writes it for
you. To hand-edit it, run `pixowl service stop` first; otherwise the running service may save
over your edits on its next setting change. If the file has a syntax error, pixowl refuses to
save anything until it's fixed, so your settings are never wiped. State (gallery slots, status) lives in
`~/.local/state/pixowl/`.

```toml
[device]
address = "…"                 # set by pixowl setup

[api]
host = "127.0.0.1"
port = 7695
token = ""                    # required before host can be anything but loopback

[display]
brightness = 20
brightness_mode = "manual"    # or "auto"
idle = "owl"                  # owl | clock | gallery
idle_after_min = 10
clock_style = 1               # 0-8 or "custom"
clock_show_date = true
clock_24h = false

[gallery]
max_kb = 300                  # per item

[service]
exit_after_idle_min = 0       # 0 = keep running

[addons.claude]
enabled = true                # false skips an installed add-on
```
