# Writing a pixowl add-on

An add-on is a Python package that the service loads at start-up. It can put a **layer** on
the screen, drive brightness, keep its own settings, and add `pixowl <name> …` commands.
Examples in this repo: [`addons/claude`](../addons/claude),
[`addons/macos_light`](../addons/macos_light) and [`addons/snake`](../addons/snake) (a CLI-only
add-on that draws pixel by pixel through the live-drawing API in [api.md](api.md)).

## Register it

```toml
# your add-on's pyproject.toml
[project.entry-points."pixowl.addons"]
weather = "pixowl_weather.addon:WeatherAddon"

[project.entry-points."pixowl.cli"]          # optional
weather = "pixowl_weather.cli:register_cli"
```

Install it into the same environment as pixowl (`pipx inject pixowl …` or `pip install -e`),
then restart the service (`pixowl service stop`; the next command starts it again).
A broken add-on shows up in `pixowl status` and never takes the service down.
`[addons.<name>] enabled = false` skips it.

## The interface

```python
class Addon(Protocol):
    name: str
    async def start(self, ctx: AddonContext) -> None: ...
    async def tick(self, now: float) -> None: ...      # called ~4x a second; keep it fast
    async def stop(self) -> None: ...
    # optional: def on_manual_brightness(self, level: int) -> None
    # optional: def info(self) -> dict      # JSON-able; shown under addon_info in /v1/status
```

`AddonContext` is the whole public API:

| Member | Use |
|---|---|
| `ctx.cfg` | Your `[addons.<name>]` section (a dict; edit it in place). |
| `ctx.save_cfg()` | Persist config changes. |
| `ctx.state_dir` | A private folder under pixowl's state dir. |
| `ctx.log` | A logger (`pixowl service logs`). |
| `ctx.set_layer(layer or None)` | Show/replace/remove your layer (`pixowl.screen.Layer`). |
| `await ctx.set_brightness(level)` | Set brightness now without changing the saved level. |
| `ctx.brightness_mode` | `"auto"` or `"manual"`. |

`Layer(name, key, gif, attention=False, active=True, priority=0)`: `gif` is a 32x32 GIF (bytes).
Change `key` only when the picture changes; the service re-sends only on a new key. Active
layers show in `auto` mode; `attention=True` breaks through anything pinned.

Rendering helpers: `pixowl.render.fonts` (3x5 pixel font, big digits), `pixowl.render.gif.gif_bytes`
(palette-safe GIF encoder), `pixowl.render.effects`.

## A complete example

```python
# pixowl_hello/addon.py: shows the minute on a blue tile
import time
from PIL import Image
from pixowl.render import fonts
from pixowl.render.gif import gif_bytes
from pixowl.screen import Layer


class HelloAddon:
    name = "hello"

    async def start(self, ctx):
        self.ctx, self.last = ctx, None

    async def tick(self, now):
        minute = time.strftime("%M")
        if minute == self.last:
            return
        self.last = minute
        img = Image.new("RGB", (32, 32), (0, 0, 60))
        fonts.draw_text3x5(img, 10, 13, minute, (255, 255, 255))
        self.ctx.set_layer(Layer(self.name, minute, gif_bytes([img], 1000)))

    async def stop(self):
        self.ctx.set_layer(None)
```

## CLI commands

```python
def register_cli(sub):                       # sub = argparse subparsers
    p = sub.add_parser("hello", help="…")
    p.add_argument("action", choices=["on", "off"])
    p.set_defaults(addon_handler=handle)

def handle(args, cfg) -> int:                # cfg = the loaded pixowl config
    ...
    return 0
```
