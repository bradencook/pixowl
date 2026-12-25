<p align="center"><img src="docs/img/owl-turn.gif" width="192" alt="pixowl's owl turning its head"></p>

# pixowl

**pixowl** brings a 32x32 iPixel Color LED panel (sold under names like Vaettlo) to life from
your computer: messages, GIFs that rotate on their own, clocks, effects, and an owl
that keeps watch when nothing else is happening.

It runs as a small background service that owns the Bluetooth connection, with a friendly
CLI and a local HTTP API on top, so other tools (a web app, a script, Claude Code) can drive
the panel too.

> Not affiliated with iPixel, Vaettlo, or the panel's manufacturer. Tested on a 32x32 panel;
> other sizes are untested.

## Install

Python 3.11+ on macOS or Linux (a Raspberry Pi works).

```bash
pipx install git+https://github.com/bradencook/pixowl
pixowl setup                 # finds your panel over Bluetooth and says hello
pixowl service install       # optional: start pixowl at login
```

On macOS the first Bluetooth scan asks for permission for your terminal app.

## Things to try

```bash
pixowl say "lunch is here" --color ff8800        # a message; it stays until you show something else
pixowl say "HALF OFF RUGS" --fit                  # sits still: smaller letters, several lines
pixowl emoji 🎉 --for 6                            # one big emoji, just for 6 seconds
pixowl show ~/Pictures/cat.gif --knockout         # save a GIF and show it, solid background blacked out
pixowl show cat fire owl                          # several things take turns
pixowl clock --style custom                       # pixowl's own clock face, from now on
pixowl list                                       # everything saved, plus owl, clock and the effects
pixowl idle owl                                   # owl or clock when nothing is happening
pixowl brightness 30                              # 0-100
pixowl auto                                       # back to normal
pixowl status                                     # what the panel and service are doing
```

Several things taking turns keep rotating after your computer sleeps: they live in the panel's
own slots. If the panel loses power it plays everything saved on it until pixowl reconnects (about
a minute) and puts back what should be showing. On a computer that's always on, like a Raspberry Pi,
set `keep_on_panel = false` under `[gallery]` in the config: then only the owl is saved on the panel,
and pixowl sends each thing when its turn comes. Full reference: [docs/cli.md](docs/cli.md).

## The web app

`pixowl web on` opens the web app to phones and computers on your Wi-Fi and prints its link
(`pixowl web off` closes it again). In it you can see what's showing, pick from everything saved
(one thing, or several taking turns), write a message with an exact preview, add a photo, GIF or
emoji (framed and cleaned up on the phone; only the finished 32×32 frames are sent), or draw a
picture dot by dot. pixowl decides what lives in the panel's slots. Made for a small computer
like a Raspberry Pi behind a shop's panel.

The **Play** screen is snake on the panel: steer with the arrow keys or WASD on a computer, or by
swiping on a phone. One person plays at a time, and the panel goes back to what it was showing
when you stop.

There is no password: while it's on, anyone on your network can change the panel. Keep it to
networks you trust.

With the panel on a Pi, `pixowl connect pixowl.local` on your laptop sends the CLI's display
commands there.

## Add-ons

Optional extras live in `addons/` and install next to pixowl:

| Add-on | What it does |
|---|---|
| [`claude`](addons/claude) | Shows [Claude Code](https://claude.com/claude-code) sessions on the panel: working, needs you, done, one tile per session. |
| [`macos_light`](addons/macos_light) | Follows your Mac's ambient light sensor for brightness and learns your preferences. |
| [`spotify`](addons/spotify) | Shows the album cover of what Spotify is playing on your Mac. Pause and the panel goes back to what it was showing. |
| [`snake`](addons/snake) | `pixowl snake`: play snake on the panel, steering from your terminal. Uses live drawing. |

```bash
pipx inject pixowl "git+https://github.com/bradencook/pixowl#subdirectory=addons/claude"
pixowl claude install
```

Writing your own: [docs/addons.md](docs/addons.md). Talking to the service over HTTP:
[docs/api.md](docs/api.md). What we've learned about the hardware:
[docs/DEVICE_NOTES.md](docs/DEVICE_NOTES.md).

## Develop

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]" -e addons/claude -e addons/macos_light -e addons/snake -e addons/spotify
.venv/bin/python -m pytest -q
```

No panel needed for the tests: they use a simulated one.

## Credits

pixowl builds on [pypixelcolor](https://github.com/lucagoc/pypixelcolor) and on the protocol work
of several other projects. See [CREDITS.md](CREDITS.md). MIT licensed.
