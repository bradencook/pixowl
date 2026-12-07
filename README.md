<p align="center"><img src="docs/img/owl-turn.gif" width="192" alt="glowl's owl turning its head"></p>

# glowl

**glowl** brings a 32x32 iPixel Color LED panel (sold under names like Vaettlo) to life from
your computer: messages, GIFs, a gallery that rotates on its own, clocks, effects, and an owl
that keeps watch when nothing else is happening.

It runs as a small background service that owns the Bluetooth connection, with a friendly
CLI and a local HTTP API on top, so other tools (a web app, a script, Claude Code) can drive
the panel too.

> Not affiliated with iPixel, Vaettlo, or the panel's manufacturer. Tested on a 32x32 panel;
> other sizes are untested.

## Install

Python 3.11+ on macOS or Linux (a Raspberry Pi works).

```bash
pipx install git+https://github.com/bradencook/glowl
glowl setup                 # finds your panel over Bluetooth and says hello
glowl service install       # optional: start glowl at login
```

On macOS the first Bluetooth scan asks for permission for your terminal app.

## Ten things to try

```bash
glowl say "lunch is here" --color ff8800        # scroll a message
glowl emoji 🎉 --secs 6                          # one big emoji
glowl show ~/Pictures/cat.gif --knockout         # a GIF, solid background blacked out
glowl effect fire --secs 10                      # plasma, fire, matrix, starfield, confetti, life, spark
glowl mode gallery ~/Pictures/pixel/ --every 30  # up to 30 images saved ON the panel; it rotates them itself
glowl mode clock --style custom                  # pin glowl's own clock face
glowl idle owl                                   # owl, clock or gallery when nothing is happening
glowl brightness 30                              # 0-100
glowl off                                        # LEDs dark, nothing lost (glowl on to wake)
glowl status                                     # what the panel and service are doing
```

The gallery keeps rotating after your computer sleeps or the panel is unplugged and plugged
back in: it lives on the panel. Full reference: [docs/cli.md](docs/cli.md).

## Add-ons

Optional extras live in `addons/` and install next to glowl:

| Add-on | What it does |
|---|---|
| [`claude`](addons/claude) | Shows [Claude Code](https://claude.com/claude-code) sessions on the panel: working, needs you, done, one tile per session. |
| [`macos_light`](addons/macos_light) | Follows your Mac's ambient light sensor for brightness and learns your preferences. |

```bash
pipx inject glowl "git+https://github.com/bradencook/glowl#subdirectory=addons/claude"
glowl claude install
```

Writing your own: [docs/addons.md](docs/addons.md). Talking to the service over HTTP:
[docs/api.md](docs/api.md). What we've learned about the hardware:
[docs/DEVICE_NOTES.md](docs/DEVICE_NOTES.md).

## Develop

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]" -e addons/claude -e addons/macos_light
.venv/bin/python -m pytest -q
```

No panel needed for the tests: they use a simulated one.

## Credits

glowl builds on [pypixelcolor](https://github.com/lucagoc/pypixelcolor) and on the protocol work
of several other projects. See [CREDITS.md](CREDITS.md). MIT licensed.
