# pixowl-macos-light

A pixowl add-on that sets the panel's brightness from your Mac's ambient light sensor.

```bash
pip install -e addons/macos_light     # from the pixowl repo
pixowl service stop                    # it restarts with the add-on on your next command
pixowl brightness auto
```

- Reads `AggregatedLux` from `/usr/libexec/corebrightnessdiag` (read-only, about 10 ms).
  Screen brightness changes don't affect it.
- With the lid closed (no sensor reading) it falls back to a day/night schedule with
  one-hour fades at dawn (7:00) and dusk (19:00).
- **It learns.** While in auto mode, `pixowl brightness N` saves "in this light, I want N".
- Does nothing on Linux or Windows.

Settings (in `~/.config/pixowl/config.toml`):

```toml
[addons.macos_light]
enabled = true
brightness_anchors = [[0.0, 1], [1.0, 70]]   # [light 0-1 (log scale), level]
brightness_schedule = { day = 35, night = 1, dawn_hour = 7, dusk_hour = 19 }
```
