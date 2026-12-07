# glowl — shareable engine + CLI for iPixel 32x32 panels (design)

> **Renamed 2026-12-07:** the project is now **pixowl** (was glowl). This document keeps the original name as a historical record.

Status: **approved** 2026-12-07 · repo: github.com/bradencook/glowl (public, MIT)

Name: **glowl** (glow + owl — owls carry messages). Package, repo and CLI command are all `glowl`;
mascot is an original pixel owl; its **head turning a full 360°** is the default idle animation
(stored on the panel in reserved slot 31; gallery keeps slots 1–30, so it runs with nothing connected) and the logo.
Braden's reference GIF is motion inspiration only — not traced or copied. Name checked free
on PyPI and GitHub on 2026-12-07.

## Intent

Braden built a working integration for his 32x32 iPixel (Vaettlo) LED panel: a daemon that owns
Bluetooth, a `glowl` CLI, on-device galleries, clocks, effects, and a Claude Code status display.
He now wants to **gift panels** and later put one, with a Pi Zero 2 W and a web app, in his dad's
flooring store for staff to send messages/GIFs. Step one (this design) is to turn today's code
into a **clean, documented, public open-source engine** with his personal setup split off:

- The **core product** is what any panel owner wants: display, galleries, clocks, messages.
- His **Claude Code status display** is a personal preference → an optional **add-on**,
  shareable if someone wants it, never built in.
- **Personal config** (his panel's address, brightness curve, paths) never enters the repo.

Success: someone with a fresh panel can install it, run one setup command, and use every core
feature from a well-documented CLI; Braden's own setup keeps working via add-ons; the future
web app and Pi need no engine redesign — they're just another client.

## Goals

1. Installable Python package `glowl`, Python ≥ 3.11. **Supported: macOS and Linux**
   (Raspberry Pi OS on a Pi Zero 2 W is the store target). **Windows: not supported yet, but
   not blocked** — the core uses portable building blocks (platformdirs-style paths, a portable
   single-instance lock, OS-specific bits behind small adapters) so it can be added later.
   Windows users (e.g. the store owner) only ever use the future web app in a browser.
2. One long-running **service** owns the BLE link; everything else talks to it over a
   **local HTTP JSON API** (replaces today's inbox-file queue).
3. `glowl` CLI = thin, friendly client of that API, with consistent verbs and good `--help`.
4. **Setup flow**: `glowl setup` scans for panels, picks/saves the address, tests the link.
5. Core features (all exist today, to be cleaned up): text/emoji, image/GIF show (fit/crop,
   background knockout), effects, built-in + custom clock faces, on-device gallery (explicit
   playlist), host-driven playlist, base mode + timed overlays, idle choice, brightness
   (manual + time schedule), power on/off.
6. **Add-on system** with two add-ons in the repo:
   - `claude` — hooks, per-session status tiles, `/color` following, keep-awake while working,
     Claude Code skill.
   - `macos-light` — auto-brightness from the MacBook ambient light sensor.
7. **Docs**: README quickstart, CLI reference, API reference, add-on guide, `DEVICE_NOTES.md`
   (hardware/protocol facts), a repo `CLAUDE.md`.
8. **Tests** that run without hardware (fake device), plus protocol byte tests.
9. Public GitHub repo on Braden's personal account, MIT license.

## Non-goals (this round)

- The web app and the Pi image/provisioning (designed for, not built).
- Anything exposed to the internet; accounts or auth beyond a local bind.
- Multiple panels per service (one address per install; keep the door open).
- Windows support and testing (designed not to block it; Claude add-on stays macOS/Linux).
- Publishing to PyPI (install from git for now).

## Anti-goals

- Braden's daily setup breaking during the move (status display, gallery, clocks, auto
  brightness must keep working through migration).
- Core code importing or knowing about Claude, macOS-only APIs, or `~/.claude`.
- Personal data in the public repo: BLE address, home paths, names, his art files.
- Re-introducing the empty-slot rotation trick (see DEVICE_NOTES).

## Constraints / known facts

- Hardware facts are in `docs/DEVICE_NOTES.md` and are authoritative (playlist command,
  slot behaviour, time set on connect, commands that never ACK, ~5–7 KB/s uploads).
- Depends on `pypixelcolor==0.5.0` and uses two private pieces (`_session.execute_command`,
  `_build_send_plan`) plus raw command bytes; isolate all of that in one `device` module.
- macOS: the BLE permission belongs to the app that launches the process. Today the daemon is
  spawned by the terminal (hooks/CLI) for that reason. A launchd-run service may not get BLE
  permission — must be tested; spawn-on-demand stays as the macOS fallback.
- Pi Zero 2 W: slow CPU, 512 MB RAM — keep rendering cheap (cache GIFs, no heavy deps).
- Hooks must stay fast (today ~67 ms, stdlib only).

## Prior art (surveyed 2026-12-07) and credit

Every borrowed piece of code, protocol fact, asset or idea is credited in `CREDITS.md` (and
inline at the borrowed code), and licenses are respected — GPL material is never copied into
the MIT core.

| Project | License | Use it for |
|---|---|---|
| [lucagoc/pypixelcolor](https://github.com/lucagoc/pypixelcolor) | MIT | **Dependency**: BLE transport, framing, text encoder. Upstream our findings (playlist command, set_time reply) as issues/PRs. |
| [hmerrett/ipixel-bridge](https://github.com/hmerrett/ipixel-bridge) | MIT | Closest relative: Python HTTP service on a Pi (aiohttp, systemd, install.sh, `--demo` simulated panel, token auth). New (6 commits, tested on 96×16). Borrow ideas/patterns, not a base. |
| [Almo7aya/openipixelcolor](https://github.com/Almo7aya/openipixelcolor) `docs/PROTOCOL.md` | GPL-2.0 | Best written protocol reference (for *their* firmware — stock-firmware facts must be re-verified). Do not flash. Reference only. |
| [cagcoach/ha-ipixel-color](https://github.com/cagcoach/ha-ipixel-color) protocol doc | see repo | Documents program mode `0x8008` = slot list — matches our verified playlist finding. Secondary reference. |
| [sphings79/ha-ble-led-pixel-display](https://github.com/sphings79/ha-ble-led-pixel-display) | GPL-3.0 | Home Assistant route; ideas (layouts, MDI icons). Its bundled art is GPL — don't copy. |
| [Wolphwood/js-ipixelcolor-library](https://github.com/Wolphwood/js-ipixelcolor-library) | CC BY-SA 4.0 | Possible later Web Bluetooth path; reference. |

Conclusion: no existing project covers on-device galleries via playlist, the custom clock, the
add-on model or 32×32-specific findings, so we build our own engine on pypixelcolor and borrow
patterns (with credit) from ipixel-bridge.

## Approaches considered

- **A. Core engine + add-ons + local API (chosen).** Clean product boundary; web app and add-ons
  are API clients/plugins. Most restructuring now; least later.
- B. One package, features toggled in config. Less work, but Claude/macOS code ships to and is
  known by the core.
- C. Tidy + document in place. Fastest, no separation; redone when the Pi arrives.

## Design

### Repo layout (monorepo)

```
glowl/                 core package
  device.py                 BLE link + raw commands (playlist, clock, delete, send_gif…)
  render/                   gif encoding, knockout, fonts, effects, clock faces, gallery encode
  service.py                the daemon: scheduler, layers, API server
  api.py                    HTTP routes (stdlib or tiny dep), JSON schemas
  cli.py                    `glowl`
  config.py                 load/merge/save config, paths
  addons.py                 add-on loading + context object
addons/claude/              glowl-claude: hook script, status renderer, skill, installer
addons/macos_light/         ambient-lux brightness
docs/  tests/  examples/    (examples/ holds generic sample art only)
```

### Runtime model

- **Service** (`glowl service run`): single instance (lock), reconnects with backoff, and runs
  all the time — launchd login agent on macOS, systemd on Linux — so host-driven modes (custom
  clock, host playlist) never silently stop. *Builder's call, flagged:* if macOS denies BLE to a
  launchd-run process, fall back to today's spawn-on-demand from the CLI/add-on and, before
  exiting, swap host-driven modes for device-side ones (built-in clock / gallery playlist).
  `glowl service install|uninstall|status|logs`.
- **Screen stack** (decided with Braden — "option B"):
  1. **Attention layers** (an add-on says "the user is needed") — always shown, even over a
     pinned mode, until resolved; then the previous screen returns (re-sending the gallery
     playlist / clock as needed).
  2. **Overlays** (timed one-offs: say/emoji/show/effect/clock) — attention cuts them short.
  3. **Pinned base mode** (clock/gallery/show/playlist/effect/say) — if set, ordinary add-on
     layers (e.g. Claude thinking/done) do NOT show.
  4. **No pinned mode ("auto")**: the highest-priority active add-on layer (Claude session
     tiles), else **idle** (owl — default — | clock | gallery).
  An add-on layer is *active* while it says so; add-ons report activity, and the core falls to
  idle after `idle_after_min` with no active layer (today: 10 min). "status" stops being a core
  mode: it is just "auto" with the Claude add-on installed.
- **API** bound to `127.0.0.1` by default; config can bind LAN (`0.0.0.0`) for the future Pi web
  app. Endpoints (sketch): `GET /v1/status`, `POST /v1/overlay` (say/emoji/show/effect/clock),
  `PUT /v1/mode`, `POST /v1/gallery`, `PUT /v1/idle`, `PUT /v1/brightness`, `PUT /v1/power`,
  `POST /v1/layers/{name}`, `POST /v1/service/{pause|resume|stop}`. File uploads as multipart or
  base64 JSON (builder's call).
- **Add-ons**: Python plugins discovered via entry points (`glowl.addons`), loaded in the
  service; they get a context (config section, logger, `set_layer()`, `set_brightness()`,
  render helpers, tick callback). External tools (hooks) talk to the add-on via files or the API.
- **CLI** spawns/ensures the service (macOS) then calls the API; clear error if the service is
  paused or the panel unreachable (fixes today's silent drop).

### Config and state

- Config: `~/.config/glowl/config.toml` (XDG on both OSes); per-add-on sections
  (`[addons.claude]`). State/cache/log: `~/.local/state/glowl/`.
- `glowl setup` writes `device.address`. Personal values live only there.
- Migration command imports `~/.claude/pixel/config.json` (address, brightness anchors, pinned
  mode, gallery slot hashes, idle, clock style) so Braden's device isn't re-uploaded.

### Claude add-on

Moves: hook.py, session tiles/compose/spark renderers, ColorWatcher, keep-awake (caffeinate),
skill. `glowl claude install` writes hooks into `~/.claude/settings.json` (merge, backup) and the
skill into `~/.claude/skills/pixel/`. Hook stays stdlib-only and writes session state files the
add-on reads each tick.

### Testing

- `FakeDevice` implementing the device interface (records commands, renders last frame to PNG)
  — used by tests and for developing the web app without a panel.
- Unit tests: command bytes (playlist, clock, delete), gallery encoding limits (≤180 frames,
  ~30 s, size cap), knockout, custom clock frame timing, screen-stack priority, config migration.
- Manual hardware checklist in docs for releases.

## Calls made by Claude (Braden can override)

- CLI verbs are redesigned freely (Braden is the only user); the Claude skill is rewritten to
  match. No compatibility shims beyond what migration needs.
- Terminal background tint moves into the Claude add-on, off by default.
- This folder becomes the public repo; old `claude_pixel/` keeps running until a single
  cutover (two services can't share the BLE link), then is deleted.
- Git identity for this repo: Braden Cook <bradencook98@gmail.com> (repo-local).

## Left to the builder

HTTP stack (stdlib vs small dep), CLI framework, exact endpoint shapes, plugin context API,
package/project tooling (pyproject + uv/pip), order of the migration steps, how much of
`render.py` splits into modules.
