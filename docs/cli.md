# glowl CLI reference

Every command talks to the glowl service on `127.0.0.1:7695` and starts it if it isn't
running. Colours are hex without `#` (`ff8800`).

## Getting connected

| Command | What it does |
|---|---|
| `glowl setup` | Scan for panels (`LED_BLE_…`), pick one, save it, restart the service, say hello. |
| `glowl status [--json]` | Connected or not, what's on screen, pinned mode, idle, brightness, add-ons, warnings. |

## Quick moments (play for `--secs`, then the panel goes back)

| Command | Notes |
|---|---|
| `glowl say TEXT [--color HEX] [--rainbow 1-9] [--anim A] [--speed N] [--bg HEX] [--secs N]` | `--anim`: `scroll_left`, `static`, `blink`, `fade`, `snowflake`, `scroll_up`. |
| `glowl emoji E [--secs N]` | One emoji, drawn by the panel. |
| `glowl show FILE [--fit] [--knockout] [--secs N]` | PNG/JPEG/GIF/WebP. `--fit` letterboxes instead of cropping; `--knockout` blacks out a solid background. |
| `glowl effect NAME [--secs N]` | `plasma`, `fire`, `matrix`, `starfield`, `confetti`, `life`, `spark`. |
| `glowl clock [--style 0-8\|custom] [--secs N]` | |

## Pinning (stays until you change it)

`glowl mode` with no arguments prints the pinned mode.

| Command | Notes |
|---|---|
| `glowl mode auto` | Default: add-on layers (e.g. Claude sessions) when active, idle screen otherwise. |
| `glowl mode clock [--style 0-8\|custom]` | |
| `glowl mode show FILE [--fit] [--knockout]` | The file is copied, so moving the original is fine. |
| `glowl mode gallery FILES/DIRS… [--every S] [--shuffle] [--knockout] [--fit] [--tempo T] [--add]` | Up to 29 items, saved **on the panel**. Keeps rotating with the computer asleep or the panel unplugged. Only changed items are re-uploaded (uploads run about 5 KB/s). `--tempo 0.6` slows animations; `--add` appends. |
| `glowl mode playlist FILES/DIRS… [--every S] [--shuffle]` | Any number of items, rotated by the computer (needs it awake). |
| `glowl mode effect NAME` | |
| `glowl mode say TEXT [--color …]` | |

Attention layers (e.g. a Claude session that needs you) still break through a pinned mode.

## Idle and appearance

| Command | Notes |
|---|---|
| `glowl idle [owl\|clock\|gallery]` | Shown when nothing is active for `display.idle_after_min` minutes. `gallery` needs a gallery to have been saved; otherwise the clock shows. |
| `glowl clock-style [0-8\|custom]` | Default face for clocks. `custom` is glowl's own face, re-sent every 10 minutes. |
| `glowl brightness [0-100\|auto\|manual]` | `auto` needs a brightness add-on (e.g. `macos_light`). |
| `glowl on` / `glowl off` | LEDs on/off. Nothing is lost. |
| `glowl preview owl\|clock\|EFFECT OUT.png` | Render a contact sheet without a panel. |

## The service

| Command | Notes |
|---|---|
| `glowl service run` | Run in the foreground (what the login service runs). |
| `glowl service install` / `uninstall` | Start at login (launchd on macOS, systemd user unit on Linux). |
| `glowl service status` / `logs` | |
| `glowl service pause` / `resume` | Release Bluetooth so the phone app can connect, then take it back. |
| `glowl service stop` | |

## Config

`~/.config/glowl/config.toml` (or `$XDG_CONFIG_HOME/glowl/config.toml`). The CLI writes it for
you. To hand-edit it, run `glowl service stop` first; otherwise the running service may save
over your edits on its next setting change. If the file has a syntax error, glowl refuses to
save anything until it's fixed, so your settings are never wiped. State (gallery slots, status) lives in
`~/.local/state/glowl/`.

```toml
[device]
address = "…"                 # set by glowl setup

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
