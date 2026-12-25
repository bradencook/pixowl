# pixowl CLI reference

Every command talks to the pixowl service on this computer (`127.0.0.1:7695`, or the port in
config.toml) and starts it if it isn't running, unless `pixowl connect` points it at a pixowl on
another computer. Colours are hex
without `#` (`ff8800`).

## Getting connected

| Command | What it does |
|---|---|
| `pixowl setup` | Scan for panels (`LED_BLE_…`), pick one, save it, restart the service, say hello. Run it on the computer next to the panel. |
| `pixowl status [--json]` | Connected or not, what's on screen, the fallback screen, brightness, add-ons, warnings. It asks the panel whether the link works right now (without connecting). After the Bluetooth link drops, it says when, and that what's on screen is unknown; pixowl keeps trying to reconnect (every minute at most) and redraws the current screen when the panel is back. |
| `pixowl connect LINK` | Send display commands to pixowl on another computer (say a Raspberry Pi). LINK is what `pixowl web` prints over there (`pixowl.local`, or `http://192.168.1.20:7695`); run `pixowl web on` there first. Like a browser, an address with no port means port 80. It checks the link answers before saving it. With no LINK, says where commands go; `--local` goes back to this computer. `setup`, `service`, `web on/off` and add-on commands always act on this computer. |
| `pixowl web [on\|off]` | Print the web app's link. `on` opens it to phones and computers on your Wi-Fi: it sets `[api] host = "0.0.0.0"`, restarts the service and prints the links. `off`: this computer only. There is no password: while it's on, anyone on the network can change the panel. |

## Showing things

Everything you show stays until you show something else or run `pixowl auto`. Add `--for SECONDS`
to show it briefly instead; then the panel goes back. Attention screens (e.g. a Claude session that
needs you) still break through. Every command explains its options: `pixowl COMMAND --help`.

| Command | Notes |
|---|---|
| `pixowl show THING… [--fit] [--knockout] [--for S]` | THING is something saved (`pixowl list`), a built-in (`owl`, `clock`, `plasma`, `fire`, `matrix`, `starfield`, `confetti`, `life`, `spark`), or a picture, GIF or folder. Pictures are saved first (as 32x32 frames, made on this computer, so it works the same against a Pi); the same picture again isn't saved twice. Several things take turns (about 30 s each), up to 29, saved in the panel's slots so it keeps rotating on its own; pixowl manages the slots. With many animations the turns get shorter (the panel's playlist is kept to 30 entries). Names match any capitals, and the start of a name is enough when only one thing starts that way. `--for` takes one thing. `--fit` letterboxes instead of cropping; `--knockout` blacks out a solid background. |
| `pixowl say TEXT [--color HEX] [--rainbow 1-9] [--anim A] [--speed N] [--bg HEX] [--for S]` | `--anim`: `scroll_left`, `static`, `blink`, `fade`, `snowflake`, `scroll_up`. |
| `pixowl say TEXT --fit [--color HEX] [--rainbow N] [--for S]` | pixowl draws it to sit still: the biggest of three fonts whose word-wrapped lines fit (4 letters × 3 lines, 5 × 4, or 8 × 5), centred, in capitals. Scrolls if it can't fit. At most 40 characters; any `--rainbow` means rainbow letters. Same drawing as the web app's preview. |
| `pixowl emoji E [--for S]` | One emoji, drawn by the panel. |
| `pixowl clock [--style 0-8\|custom\|picture] [--picture NAME] [--for S]` | `--style` also becomes the face for every clock from then on (the fallback clock, the web app's Clock). With `--for` it only tries the face. `custom` and `picture` are pixowl's own faces, re-sent every 10 minutes; only these show exactly as previewed in the web app. `--picture NAME` picks the picture clock: a sky-blue background with the saved picture on the left (its own background turns sky blue; white inside the drawing stays white) (pixel for pixel if it fits 17x30) and the time on the right, both centred top to bottom. |
| `pixowl auto` | Back to normal: add-on screens (e.g. Claude sessions) while they're active, the fallback screen otherwise. |

## What's saved

The same collection the web app shows. It lives with the service (on the Pi, if that's where the
panel is).

| Command | Notes |
|---|---|
| `pixowl add FILES/FOLDERS… [--name N] [--fit] [--knockout] [--grid]` | Save without showing. `--name` works with one file. `--grid` is for pixel art drawn on grid paper (squares with dark lines between): it reads one pixel per square and keeps the art at its true size. |
| `pixowl list` | Saved things (newest first), then the built-ins. What's on the panel is marked ▶. |
| `pixowl remove THING…` | Delete saved things. Built-ins can't be removed. |

## Fallback and appearance

| Command | Notes |
|---|---|
| `pixowl idle [owl\|clock] [--after MIN]` | The fallback: what the panel shows once no add-on screen (e.g. a Claude session) has had activity for `--after` minutes, or right away when there are none (default 10, `0` = right away; stored as `display.idle_after_min`). |
| `pixowl brightness [0-100\|auto\|manual]` | `auto` needs a brightness add-on (e.g. `macos_light`). |
| `pixowl on` / `pixowl off` | LEDs on/off. Off stays off (add-ons and idle screens won't wake it, and it survives a restart) until `pixowl on` or something you show. Nothing is lost. If the Bluetooth link drops (say the panel was unplugged, which turns it back on), pixowl forgets "off" rather than guess. |
| `pixowl preview owl\|clock\|EFFECT OUT.png` | Render a contact sheet without a panel. |

## Claude Code add-on

| Command | Notes |
|---|---|
| `pixowl claude` | Show your sessions: starts the service if needed, goes back to auto and lists each session with what the panel shows for it. |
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
save anything until it's fixed, so your settings are never wiped. State (saved things, panel slots, status) lives in
`~/.local/state/pixowl/`. `pixowl connect` keeps the other computer's address in
`~/.config/pixowl/remote.json`.

```toml
[device]
address = "…"                 # set by pixowl setup

[api]
host = "127.0.0.1"
port = 7695
                              # host = "0.0.0.0" (pixowl web on) opens it to your network; no password

[display]
brightness = 20
brightness_mode = "manual"    # or "auto"
idle = "owl"                  # owl | clock
idle_after_min = 10
clock_style = 1               # 0-8, "custom" or "picture"
clock_picture = ""            # the saved picture the picture clock was set from (it keeps its own copy)
clock_show_date = true
clock_24h = false

[gallery]
max_kb = 300                  # per item
keep_on_panel = true          # false: save only the owl on the panel, so that's all it shows after a power
                              # cut. Things taking turns are then sent one at a time, so pixowl must keep running

[service]
exit_after_idle_min = 0       # 0 = keep running

[addons.claude]
enabled = true                # false skips an installed add-on
```
