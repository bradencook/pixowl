# pixowl

Python service + CLI for a 32x32 iPixel BLE LED panel. One aiohttp service owns Bluetooth
(`pixowl/service.py`) and serves a local API (`pixowl/api.py`); the CLI (`pixowl/cli.py`) is a
thin client. Optional add-ons live in `addons/` and plug in through entry points.

## Commands

- Setup: `python -m venv .venv && .venv/bin/pip install -e ".[dev]" -e addons/claude -e addons/macos_light -e addons/snake -e addons/spotify`
- Tests (no panel needed): `.venv/bin/python -m pytest -q`. Run the full suite before every commit.
- Run the service in the foreground: `.venv/bin/pixowl service run`
- Web app styles: after changing classes in `pixowl/web/app/*.js` or `input.css`, run
  `scripts/build-web-css.sh` (Tailwind + daisyUI, no Node) and commit the rebuilt `style.css`.

## Rules that must not be broken

- **Start rotation with an explicit playlist command, never by showing an empty slot.** The
  panel freezes on a single slot otherwise (`pixowl/protocol.py`, DEVICE_NOTES "Rotation").
- **Send GIFs we encoded ourselves** (`pixowl.render.gif`), as raw bytes. The library's own
  `send_image` re-encodes them about 4x larger.
- **All private pypixelcolor API use stays inside `BleDevice`** in `pixowl/device.py`. The rest of
  the code talks to the `Device` protocol and is tested with `FakeDevice`.
- **Core never knows about add-ons:** nothing in `pixowl/` may reference Claude, `~/.claude`, or
  macOS-only APIs. `tests/addons/test_claude.py` enforces part of this.
- **Public repo: no personal data.** No real BLE addresses (tests use the all-zero one), no home-directory
  paths, no personal emails, no personal art. `tests/test_repo_hygiene.py` enforces it.
- **Credit what you borrow** in `CREDITS.md` in the same change, and respect licenses: no GPL
  code or assets in this MIT repo.
- **Write down every verified hardware finding** in `docs/DEVICE_NOTES.md`, and retract wrong
  theories there.
- **Gallery item hashes are a compatibility contract.** Changing `item_hash` inputs or
  `GALLERY_ENCODER` re-uploads every user's gallery; bump the encoder tag deliberately.

## Read before you work on…

| Area | Read |
|---|---|
| Anything that sends bytes to the panel | `docs/DEVICE_NOTES.md` |
| API routes, status codes, auth | `docs/api.md` |
| Add-ons (`addons/`, `pixowl/addons.py`) | `docs/addons.md` |
| CLI verbs and config keys | `docs/cli.md` |
| A release | `docs/hardware-checklist.md` |
| Why it's built this way | `docs/superpowers/specs/2026-12-07-pixowl-engine-design.md` |
