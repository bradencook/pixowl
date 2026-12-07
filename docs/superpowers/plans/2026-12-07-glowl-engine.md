# glowl engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn `claude_pixel/` into `glowl` — a public, documented engine + CLI for iPixel 32x32 panels with a local HTTP API — plus two optional add-ons (Claude Code status, macOS ambient brightness), then cut Braden's Mac over to it.

**Architecture:** One long-running async service owns the BLE link (pypixelcolor) and decides what the panel shows via a pure screen-stack resolver; the CLI, future web app and external tools talk to it over an aiohttp JSON API on `127.0.0.1:7695`. Add-ons are in-process plugins found through entry points; the core never imports Claude or macOS code.

**Tech Stack:** Python ≥ 3.11, pypixelcolor==0.5.0, Pillow, aiohttp, tomli-w, filelock; pytest + pytest-asyncio + pytest-aiohttp; hatchling packaging.

**Spec:** `docs/superpowers/specs/2026-12-07-glowl-engine-design.md` (hardware facts: `docs/DEVICE_NOTES.md`)

## Global Constraints

- Name everywhere: package/repo/CLI `glowl`; add-on packages `glowl-claude` (module `glowl_claude`) and `glowl-macos-light` (module `glowl_macos_light`).
- Python ≥ 3.11. Supported OS: macOS + Linux. Windows not supported but not blocked: no `fcntl`, `/proc`, or hard-coded `/` paths in `glowl/` (OS bits behind `glowl/paths.py`, `filelock`, `glowl/servicemgr.py`).
- Core `glowl/` must never import `glowl_claude`, `glowl_macos_light`, or reference `~/.claude`.
- Config `~/.config/glowl/config.toml` (honour `XDG_CONFIG_HOME`); state/log/cache `~/.local/state/glowl/` (honour `XDG_STATE_HOME`); Windows fallback `%APPDATA%\glowl` / `%LOCALAPPDATA%\glowl`.
- API default bind `127.0.0.1:7695`. Binding any other host requires `api.token` (service refuses to start otherwise).
- Never start rotation with `show_slot(<empty>)`; rotation = playlist command only (DEVICE_NOTES).
- Only GIFs produced by `glowl.render` are ever written to the device (corrupt slot data can bootloop it).
- Gallery hash scheme and `GALLERY_ENCODER = "v8-30s-180f"` stay byte-identical to `claude_pixel/` so migration doesn't re-upload Braden's slots: per item `sha1(file_bytes + json.dumps([every, fit, knockout, GALLERY_ENCODER, max_kb, tempo]).encode()).hexdigest()[:16]`.
- Gallery limits: ≤ 30 items (slots 1–30), ≤ 180 frames/item, ~30 s/item. **Slot 31 is reserved for the owl mascot.** Verified storage is 3.5 MB total: warn (don't block) when a gallery's total upload exceeds `VERIFIED_STORAGE_BYTES = 3_500_000`.
- Idle choices: `owl` (default), `clock`, `gallery`. The owl is original art (Braden's reference GIF is inspiration for the head-turn motion only — never traced or copied).
- No personal data in the repo: no BLE address, home-directory paths, emails other than in git metadata, Braden's art.
- Every borrowed code/fact/idea is credited in `CREDITS.md` in the same commit (and inline at borrowed code). No GPL code or assets copied.
- Hooks stay fast: Claude hook < 150 ms, stdlib + `glowl.paths` only.
- MIT license. Commit identity is repo-local (already set). Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Old `claude_pixel/` keeps working untouched until Task 15 (cutover).

## Review Focus

1. **Panel unreachable** (unplugged, out of range, phone app holding the link): CLI commands must fail within ~15 s with "panel not reachable" and exit 1, never hang; service keeps retrying with backoff. → tests in Task 6 and Task 9.
2. **Service paused / not running**: CLI says so plainly (paused → "run `glowl service resume`"); never silently drops a command. → tests in Task 8 and Task 9.
3. **Bad image input** (not an image, 0 frames, > 20 MB, 4000×4000 PNG): rejected with a readable 400 before anything touches the device. → tests in Task 4 and Task 8.
4. **No/invalid config** (fresh install, broken TOML): service starts with defaults, `status` says "no panel configured — run `glowl setup`" or shows the TOML error. → tests in Task 1 and Task 6.
5. **Two services at once** (launchd + a manual `service run`): second exits immediately with a message. → test in Task 6.

---

### Task 1: Package scaffold, paths, config and state

**Files:**
- Create: `pyproject.toml`, `LICENSE` (MIT, "Braden Cook"), `glowl/__init__.py` (version `0.1.0`, no heavy imports), `glowl/__main__.py` (→ `glowl.cli.main`), `glowl/paths.py`, `glowl/config.py`, `tests/conftest.py`, `tests/test_config.py`

**Interfaces:**
- Produces:
  - `paths.config_dir() -> Path`, `paths.state_dir() -> Path`, `paths.config_path()`, `paths.state_path()` (`state.json`), `paths.log_path()` (`service.log`), `paths.lock_path()` (`service.lock`), `paths.pinned_dir()`, `paths.status_path()` (`status.json`). Pure, stdlib only, no directory creation; `paths.ensure_dirs()` creates them.
  - `config.DEFAULTS: dict` =
    `{"device": {"address": "", "name": ""}, "api": {"host": "127.0.0.1", "port": 7695, "token": ""}, "display": {"brightness": 20, "brightness_mode": "manual", "idle": "owl", "idle_after_min": 10, "clock_style": 1, "clock_show_date": True, "clock_24h": False}, "gallery": {"max_kb": 300}, "service": {"exit_after_idle_min": 0}, "pinned": {"kind": "auto"}, "addons": {}}`
  - `config.load_config(path: Path | None = None) -> dict` — deep-merged over DEFAULTS; missing file → defaults; invalid TOML → defaults plus `cfg["_error"] = "<message>"`.
  - `config.save_config(cfg: dict, path: Path | None = None) -> None` — atomic write (tmp + `os.replace`), drops keys starting with `_`.
  - `config.load_state() -> dict` / `config.save_state(state: dict) -> None` — JSON at `paths.state_path()`, atomic.

- [ ] **Step 1: Write failing tests** in `tests/test_config.py` (use `monkeypatch.setenv("XDG_CONFIG_HOME", tmp)` / `XDG_STATE_HOME` via a `tmp_home` fixture in `conftest.py`):
  - `test_paths_honour_xdg`: `config_path() == tmp/"glowl"/"config.toml"`, `state_path() == tmp_state/"glowl"/"state.json"`.
  - `test_missing_config_gives_defaults`: `load_config()["api"]["port"] == 7695` and `"_error" not in cfg`.
  - `test_partial_config_deep_merges`: file `[display]\nbrightness = 5` → `cfg["display"]["brightness"] == 5` and `cfg["display"]["idle"] == "clock"`.
  - `test_invalid_toml_reports_error`: file `"[display"` → defaults + `cfg["_error"]` non-empty.
  - `test_save_roundtrip_drops_private_keys`: save `{..., "_error": "x"}` → reload has no `_error`, values equal.
- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_config.py -v` → FAIL (module missing).
- [ ] **Step 3:** Write `pyproject.toml` (hatchling; deps `pypixelcolor==0.5.0`, `Pillow`, `aiohttp`, `tomli-w`, `filelock`; optional `dev = [pytest, pytest-asyncio, pytest-aiohttp]`; script `glowl = "glowl.cli:main"`; `asyncio_mode = "auto"` under `[tool.pytest.ini_options]`), then `paths.py`, `config.py`. `pip install -e ".[dev]"` into `.venv`.
- [ ] **Step 4:** Run tests → PASS.
- [ ] **Step 5:** Commit `feat: glowl package scaffold with paths and config`.

### Task 2: Protocol byte builders

**Files:** Create `glowl/protocol.py`, `tests/test_protocol.py`

**Interfaces:**
- Produces (all pure, return `bytes`, raise `ValueError` on bad input):
  - `playlist(slots: Sequence[int])` — `[6+n, 0, 0x08, 0x80, n & 0xFF, n >> 8, *slots]`; empty list or slot ∉ 1..255 → ValueError.
  - `delete_slot(n: int)` — `07 00 02 01 01 00 n`, n ∈ 0..255.
  - `clock_mode(style: int, h24: bool, show_date: bool, when: datetime)` — `0B 00 06 01 style h24 show_date YY MM DD DOW` (DOW = `weekday()+1`), style ∈ 0..8.
  - `set_time(when: datetime)` — `08 00 01 80 HH MM SS 00`.

- [ ] **Step 1: Failing tests:**
  - `playlist([1,2,3,4,5]) == bytes.fromhex("0b00088005000102030405")`
  - `playlist(list(range(1,31)))[:6] == bytes.fromhex("240008801e00")`
  - `pytest.raises(ValueError, playlist, [])`, `playlist([0])`, `playlist([256])`
  - `delete_slot(30) == bytes.fromhex("0700020101001e")`
  - `clock_mode(1, False, True, datetime(2026,12,7,7,8)) == bytes.fromhex("0b000601010001" "1a0c0701")`
  - `set_time(datetime(2026,12,7,7,8,25)) == bytes.fromhex("0800018007081900")`
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Add a "Protocol sources" entry to a new `CREDITS.md` (pypixelcolor — MIT; cagcoach/ha-ipixel-color protocol doc for program mode 0x8008). Commit `feat: protocol byte builders`.

### Task 3: Device interface, BLE device, fake device

**Files:** Create `glowl/device.py`, `tests/test_device.py`

**Interfaces:**
- Consumes: `glowl.protocol.*`
- Produces:
  - `class DeviceError(Exception)`
  - `class Device(Protocol)` with: `connected: bool`; `async connect() -> None` (raises DeviceError); `async disconnect()`; `async send_raw(cmd: bytes, timeout: float = 12)`; `async send_gif(data: bytes, slot: int = 0, timeout: float = 30)`; `async play_slots(slots: Sequence[int])`; `async delete_slot(n: int)`; `async clock(style: int, show_date: bool, h24: bool)`; `async text(text: str, color: str = "ffffff", rainbow: int = 0, anim: str = "scroll_left", speed: int = 75, bg: str | None = None)`; `async brightness(level: int)`; `async power(on: bool)`; `async set_time()`.
  - `class BleDevice(Device)(address: str, connect_timeout: float = 20)` — wraps `pypixelcolor.AsyncClient`; `send_gif` via `client._session.execute_command(lambda: _build_send_plan(data, True, plan_name="raw_gif", save_slot=slot))`; `send_raw` via `single_window_plan`; `set_time` sends `protocol.set_time(now)` and **treats TimeoutError as success** (device replies with info, not ACK). Any other failure → disconnect + `DeviceError`. All pypixelcolor private usage lives only in this class.
  - `class FakeDevice(Device)` — `calls: list[tuple[str, tuple]]`, `slots: dict[int, bytes]`, `fail_connect: bool = False`, `last_gif: bytes | None`; `send_gif(slot>0)` stores into `slots`; `play_slots` with no stored slot among them records but changes nothing (mirrors firmware ignoring empty lists).
  - `async scan(timeout: float = 8) -> list[tuple[str, str]]` — `(address, name)` for BLE names starting `LED_BLE`.

- [ ] **Step 1: Failing tests** (FakeDevice only): `test_fake_records_calls` (`await d.play_slots([1,2])` → `("play_slots", ([1,2],))` in calls); `test_fake_connect_failure` (`fail_connect=True` → `DeviceError`); `test_fake_stores_slots` (`send_gif(b"GIF89a…", slot=3)` → `slots[3]`).
- [ ] **Step 2–4:** Run → FAIL, implement both classes, run → PASS.
- [ ] **Step 5:** Commit `feat: device interface with BLE and fake implementations`.

### Task 4: Render package (core art only)

**Files:**
- Create: `glowl/render/__init__.py`, `fonts.py`, `gif.py`, `knockout.py`, `effects.py`, `gallery.py`, `clockface.py`, `preview.py`; `tests/test_render.py`; `tests/data/` (tiny generated fixtures only)
- Source: move code from `claude_pixel/render.py` (copy; old file stays until Task 15). Claude-only pieces (`spark`, `checkmark`, `xmark`, `bang`, `burst`, `marching_border`, `tool_trail`, `tile_frames`, `grid_for`, `compose`, tool/session colours) do **not** move here — Task 11 takes them.

**Interfaces:**
- Produces:
  - `fonts`: `FONT3x5`, `draw_text3x5(img, x, y, text, color)`, `text_width3x5(text) -> int`, `draw_big(img, x, y, text, color)`, `big_width(text) -> int`.
  - `gif`: `gif_bytes(frames, ms=85, colors=40, reserve=()) -> bytes`, `encode_hold(frames, durs, colors=96) -> bytes`, `load_frames(path, fit=False, knockout=False) -> tuple[list[Image], list[int]]`, `prepare_file(path, fit=False, max_frames=48, knockout=False) -> bytes`, `validate_image(path) -> None` (raises `InvalidImage(msg)`: unreadable/not an image, 0 frames, file > 20 MB, either side > 2048 px).
  - `knockout.knockout_bg(img, thresh=48) -> Image`.
  - `effects.EFFECTS: tuple[str, ...]`, `effect_frames(name, n=32) -> tuple[list[Image], int]` (plasma, fire, matrix, starfield, confetti, life, spark — `spark` here is a generic sparkle, not the Claude spark).
  - `gallery`: `GALLERY_MAX_SLOTS = 30`, `OWL_SLOT = 31`, `VERIFIED_STORAGE_BYTES = 3_500_000`, `GALLERY_MAX_SECS = 30.0`, `GALLERY_MAX_FRAMES = 180`, `GALLERY_ENCODER = "v8-30s-180f"`, `gallery_gif(path, secs=30, fit=False, knockout=False, max_bytes=150_000, max_frames=180, tempo=1.0, min_tempo=0.3) -> tuple[bytes, float]`, `item_hash(path, opts: list) -> str` (the Global-Constraints hash).
  - `clockface`: `CLOCK_STEP = 10`, `CLOCK_SPAN_MIN = 30`, `clock_frame(t: float) -> Image`, `clock_gif(start: float, minutes=30, step=10) -> bytes`.
  - `preview.contact_sheet(frames, path, scale=8, every=4)`.

- [ ] **Step 1: Failing tests:**
  - `test_gallery_still_is_30s`: a generated 32×32 PNG → `secs` ≈ 30 (±0.5) and frame count ≤ 30.
  - `test_gallery_long_animation_capped`: generated 400-frame GIF → output frames ≤ 180 and `len(data) <= 150_000`.
  - `test_item_hash_matches_legacy`: for a fixture file and opts `[30.0, "crop", True, "v8-30s-180f", 300, 0.6]`, `item_hash` equals the value computed with the legacy formula inline in the test.
  - `test_knockout_white_bg_keeps_white_body`: white bg + white blob enclosed by black outline → border pixels black, enclosed white kept.
  - `test_clock_gif_first_frame_aligns`: `clock_gif(start=1000.0+3.0)` → first frame duration 7000 ms, total ≈ 30 min.
  - `test_validate_rejects_non_image` (a `.gif` containing text → `InvalidImage`) and `test_validate_rejects_huge` (4000×4000 PNG → `InvalidImage`).
- [ ] **Step 2–4:** Run → FAIL, move/adapt code, run → PASS.
- [ ] **Step 5:** Commit `feat: render package (gif encoding, knockout, effects, gallery, clock face)`.

### Task 4a: Owl mascot (idle animation + logo)

**Files:** Create `glowl/render/owl.py`, `tests/test_owl.py`; Create `docs/img/` (logo PNGs written by a script, Task 14 uses them), `scripts/make_logo.py`

**Interfaces:**
- Consumes: `glowl.render.gif.encode_hold` / `gif_bytes`.
- Produces: `owl_frames() -> tuple[list[Image], list[int]]` (frames + per-frame ms), `owl_gif() -> bytes`, `OWL_PALETTE: dict[str, tuple]`.

**Art direction (decided with Braden):** an original 32×32 pixel owl perched on a short post, warm browns/tans with big amber eyes; the idle motion is the head turning a **full 360°** while the body stays still:
front (hold ~3 s, one slow blink) → ¾ left → left profile (beak points left) → back of head (feather pattern, no eyes, hold ~0.6 s) → right profile → ¾ right → front (tiny settle bob) → pause ~4 s → loop. Total loop ≈ 10–12 s. Draw head views as hand-placed pixel maps in code (not traced from any image); body/post drawn once. Black background (LEDs off). Must look good at brightness 1–5 (avoid dark browns below ~(60,35,15) — they vanish on LEDs; check with a contact sheet).

- [ ] **Step 1: Failing tests:** `test_owl_frames_32x32` (all frames 32×32 RGB); `test_owl_loop_length` (sum(durations) between 9000 and 13000 ms); `test_owl_head_turn_has_back_view` (some frame has no amber-eye pixels in the head region while the body region is unchanged vs frame 0); `test_owl_gif_small` (`len(owl_gif()) < 60_000`, frames ≤ 180).
- [ ] **Step 2–4:** Run → FAIL, draw the owl, render `glowl preview owl /tmp/owl.png` contact sheet and show it to Braden; iterate on his feedback; run → PASS.
- [ ] **Step 5: Hardware check (Braden's panel, old daemon paused):** with slots 1–30 occupied, upload the owl to slot 31 and `play_slots([31])` → owl turns; then `play_slots(1..30)` → gallery still rotates. Record the result in `docs/DEVICE_NOTES.md` (slot 31 verified or not). If slot 31 fails, fall back to `GALLERY_MAX_SLOTS = 29`, `OWL_SLOT = 30` and tell Braden.
- [ ] **Step 6:** `scripts/make_logo.py` writes `docs/img/owl-front.png` (front frame upscaled ×16 nearest) and `docs/img/owl-turn.gif` (full loop ×8) for the README. Commit `feat: owl mascot idle animation and logo`.

### Task 5: Screen-stack resolver (option B)

**Files:** Create `glowl/screen.py`, `tests/test_screen.py`

**Interfaces:**
- Produces:
  - `@dataclass Layer(name: str, key: str, gif: bytes | None, attention: bool = False, active: bool = True, priority: int = 0)`
  - `@dataclass Overlay(op: str, params: dict, until: float, key: str)`
  - `@dataclass ScreenState(pinned: dict, overlay: Overlay | None, layers: dict[str, Layer], idle: str, idle_after_s: float, last_active: float, gallery_ready: bool)  # idle ∈ owl|clock|gallery`
  - `@dataclass(frozen=True) Screen(kind: str, key: tuple, payload: object)` — kind ∈ `attention | overlay | pinned | layer | idle`
  - `decide(state: ScreenState, now: float) -> Screen`. Order: (1) attention layers (highest priority, then name); (2) overlay while `now < until`; (3) pinned if `kind != "auto"`; (4) top layer by priority if any layer is active or `now - last_active < idle_after_s`; (5) idle: `"gallery"` only if `idle == "gallery" and gallery_ready`; `"owl"` if `idle == "owl"`; else `"clock"`.

- [ ] **Step 1: Failing tests:** `test_attention_beats_pinned_clock`; `test_attention_cuts_overlay`; `test_overlay_beats_pinned`; `test_pinned_hides_normal_layers`; `test_auto_shows_top_priority_layer`; `test_inactive_layers_fall_to_idle_after_timeout` (last_active = now − 601, idle_after 600 → idle clock); `test_idle_gallery_needs_gallery_ready` (idle "gallery", gallery_ready False → `payload == "clock"`); `test_idle_owl` (idle "owl" → `payload == "owl"`); `test_expired_overlay_ignored`.
- [ ] **Step 2–4:** Run → FAIL, implement, run → PASS.
- [ ] **Step 5:** Commit `feat: screen-stack resolver`.

### Task 6: Service core

**Files:** Create `glowl/service.py`, `glowl/lock.py`, `tests/test_service.py`
- Source: behaviour from `claude_pixel/daemon.py` (`draw`, `gallery`, `play_slots`, `custom_clock`, `builtin_clock`, `show_idle`, `playlist_item`, connect/backoff, `write_status`) minus sessions/tints/keep-awake/brightness-learning.

**Interfaces:**
- Consumes: Tasks 1–5.
- Produces:
  - `lock.single_instance() -> filelock.FileLock | None` (None = another service holds it).
  - `class Service(cfg: dict, state: dict, device: Device, addons: list | None = None, clock: Callable[[], float] = time.time)`:
    - `async tick() -> None` — reconnect with backoff (1, 2, 4 … 60 s), build `ScreenState`, `decide()`, redraw only when `Screen.key` changes; custom clock key adds `int(now // 600)`; host playlist advances per `every`; calls `addon.tick(now)`; writes `paths.status_path()`.
    - `async overlay(op: str, params: dict, secs: float) -> None` — raises `DeviceError` if the panel can't be reached within 15 s.
    - `async set_mode(mode: dict) -> bool` — validates, copies files to `paths.pinned_dir()/<kind>-<ts>/`, saves config; returns whether it was applied now (False when unreachable — applied on reconnect).
    - `async ensure_owl() -> None` — uploads `render.owl.owl_gif()` to `OWL_SLOT` once (hash of the bytes stored in state as `owl_hash`; re-upload only if the art changes); idle `owl` = `device.play_slots([OWL_SLOT])`, so the owl keeps turning with nothing connected.
    - `async sync_gallery(mode: dict) -> None` — upload only changed slots (item_hash), delete leftover slots, then `device.play_slots(range(1, n+1))`; persists `gallery_slots`, `gallery_sig`, `gallery_count` in state.
    - `set_idle(kind)`, `async set_brightness(level: int | None = None, mode: str | None = None)` (manual level in auto mode calls `addon.on_manual_brightness(level)` where present), `async set_power(on)`, `set_clock_style(style: int | str)`, `set_layer(name: str, layer: Layer | None)`, `pause()`, `resume()`, `status() -> dict` (keys: `connected, paused, screen, pinned, idle, brightness, address, error, addons`).
    - `async run() -> None` — main loop (0.25 s); in spawn mode (`service.exit_after_idle_min > 0`) exits after that long on idle, first swapping custom clock → built-in face and host playlist → idle device-side mode (owl, built-in clock or gallery playlist).
    - `paused` service: `overlay`/`set_*` raise `ServicePaused`.

- [ ] **Step 1: Failing tests** (FakeDevice + fake clock):
  - `test_gallery_uses_playlist_not_empty_slot`: set_mode gallery with 3 fixture files → calls include `play_slots([1,2,3])` and no `show_slot`.
  - `test_gallery_reupload_only_changed`: second sync with one file changed → exactly one `send_gif`.
  - `test_gallery_rejects_31_items` → ValueError.
  - `test_gallery_warns_over_verified_storage`: items totalling > 3.5 MB → `status()["warnings"]` mentions the verified limit; upload still happens.
  - `test_attention_layer_interrupts_pinned_then_restores_gallery`: pinned gallery, set attention layer → layer gif sent; clear layer → `play_slots` re-sent.
  - `test_idle_owl_uploads_once_and_plays_slot_31`: two idle entries → one `send_gif(slot=31)`, `play_slots([31])` each time.
  - `test_custom_clock_refreshes_every_10_min`: advance clock 601 s → second `send_gif`.
  - `test_unreachable_panel_overlay_raises` (`fail_connect=True` → `DeviceError` within the timeout, fake time).
  - `test_no_address_status_message`: empty address → `status()["error"] == "no panel configured — run glowl setup"`.
  - `test_config_error_surfaces_in_status`: cfg with `_error` → status error contains it.
  - `test_second_instance_refused`: holding `single_instance()` → second call returns None.
  - `test_spawn_mode_exit_swaps_custom_clock`: exit path calls `clock(1, …)`.
- [ ] **Step 2–4:** Run → FAIL, implement, run → PASS.
- [ ] **Step 5:** Commit `feat: glowl service core`.

### Task 7: Add-on framework

**Files:** Create `glowl/addons.py`, `tests/test_addons.py`

**Interfaces:**
- Produces:
  - `class Addon(Protocol)`: `name: str`; `async start(ctx: AddonContext)`; `async tick(now: float)`; `async stop()`; optional `on_manual_brightness(level: int)`; optional module-level `register_cli(subparsers) -> None` exposed via entry point group `glowl.cli`.
  - `class AddonContext(service: Service, name: str)`: `cfg: dict` (its `addons.<name>` section), `save_cfg()`, `state_dir: Path` (`paths.state_dir()/name`), `log: logging.Logger`, `set_layer(layer: Layer | None)`, `set_brightness(level: int)`, `brightness_mode -> str`.
  - `load_addons(cfg: dict) -> list[Addon]` — `importlib.metadata.entry_points(group="glowl.addons")`, skip where `cfg["addons"][name]["enabled"] is False`, log and skip on import/start errors (never crash the service).

- [ ] **Step 1: Failing tests:** `test_broken_addon_is_skipped` (entry point raising on import → service still starts, status lists it as failed); `test_disabled_addon_not_loaded`; `test_ctx_set_layer_reaches_service`.
- [ ] **Step 2–4:** Run → FAIL, implement, run → PASS.
- [ ] **Step 5:** Commit `feat: add-on framework`.

### Task 8: HTTP API and client

**Files:** Create `glowl/api.py`, `glowl/client.py`, `tests/test_api.py`

**Interfaces:**
- Consumes: `Service` methods (Task 6).
- Produces:
  - `api.create_app(service: Service, token: str = "") -> aiohttp.web.Application`. Routes (JSON in/out):
    `GET /v1/status`; `POST /v1/overlay {op, secs?, ...}` (op ∈ say/emoji/show/effect/clock; show takes `path` (localhost only) or `image_b64`+`filename`);
    `PUT /v1/mode {kind, ...}` (kind ∈ auto/clock/gallery/show/playlist/effect/say);
    `PUT /v1/idle {kind}`; `PUT /v1/brightness {level}|{mode}`; `PUT /v1/power {on}`; `PUT /v1/clock-style {style}`;
    `POST /v1/layers/{name} {gif_b64, attention?, active?, priority?}`; `DELETE /v1/layers/{name}`;
    `POST /v1/service/{pause|resume|stop}`.
    Errors: 400 `{"error": msg}` (validation/InvalidImage), 401 bad token, 409 `{"error": "paused"}`, 503 `{"error": "panel not reachable"}`.
  - `api.serve(service, host, port, token) -> None` — refuses (raises `ValueError`) when `host` is not loopback and `token` is empty.
  - `client.Client(base_url: str = "http://127.0.0.1:7695", token: str = "")`: `request(method, path, body=None) -> dict` (stdlib `urllib`, timeout 20 s), raises `GlowlError(message, status)`; `ensure_service(timeout: float = 5) -> None` spawns `[sys.executable, "-m", "glowl", "service", "run"]` detached when not reachable.

- [ ] **Step 1: Failing tests** (pytest-aiohttp `aiohttp_client` + FakeDevice service): `test_status_ok`; `test_overlay_say`; `test_show_rejects_non_image_400`; `test_paused_returns_409`; `test_unreachable_returns_503`; `test_token_required_when_set` (401 without header); `test_serve_refuses_lan_without_token`; `test_path_upload_refused_from_non_loopback`.
- [ ] **Step 2–4:** Run → FAIL, implement, run → PASS.
- [ ] **Step 5:** Commit `feat: HTTP API and client`.

### Task 9: CLI

**Files:** Create `glowl/cli.py`, `tests/test_cli.py`

**Interfaces:**
- Consumes: `client.Client`, `device.scan`, `config`, `render.preview`, entry points `glowl.cli`.
- Produces `main(argv: list[str] | None = None) -> int`. Commands (argparse subcommands):
  `setup` (scan → choose → save address → test with `say "hi"`), `status [--json]`, `say TEXT [--color HEX] [--rainbow N] [--anim A] [--speed N] [--bg HEX] [--secs N]`, `emoji E [--secs N]`, `show FILE [--fit] [--knockout] [--secs N]`, `effect NAME [--secs N]`, `clock [--style 0-8|custom] [--secs N]`,
  `mode [auto|clock|gallery|show|playlist|effect|say] ...` (gallery/playlist: `FILES... [--every S] [--shuffle] [--knockout] [--fit] [--tempo X] [--add]`),
  `idle [owl|clock|gallery]`, `clock-style [0-8|custom]`, `brightness [0-100|auto|manual]`, `on`, `off`, `preview WHAT OUT.png` (WHAT includes `owl`, effects, `clock`), `service {run,install,uninstall,status,logs,pause,resume,stop}`, `migrate [--from PATH]` (Task 13), plus add-on subcommands.
  Every command calls `ensure_service()` first (except `setup`, `preview`, `service run/install/uninstall`). Errors print one line to stderr and return 1; 409 → "glowl is paused — run `glowl service resume`"; 503 → "panel not reachable — is it powered on and is the phone app closed?".

- [ ] **Step 1: Failing tests** (monkeypatch `Client.request`): `test_say_builds_overlay_request`; `test_mode_gallery_sends_absolute_paths`; `test_paused_message_and_exit_code`; `test_unreachable_message_and_exit_code`; `test_help_lists_commands` (`main(["--help"])` exits 0 and mentions `setup`, `mode`, `idle`).
- [ ] **Step 2–4:** Run → FAIL, implement, run → PASS.
- [ ] **Step 5:** Commit `feat: glowl CLI`.

### Task 10: Run as a background service (launchd / systemd)

**Files:** Create `glowl/servicemgr.py`, `tests/test_servicemgr.py`; Modify `docs/DEVICE_NOTES.md` (record the macOS BLE-under-launchd result)

**Interfaces:**
- Produces: `launchd_plist(python: str) -> str` (label `dev.glowl.service`, `RunAtLoad`, `KeepAlive`, stdout/err → `paths.log_path()`), `systemd_unit(python: str) -> str` (user unit, `Restart=on-failure`), `install() / uninstall() / is_installed() -> bool`, `logs(n: int = 50) -> str`.

- [ ] **Step 1: Failing tests:** plist contains `<string>-m</string><string>glowl</string>` and the label; unit contains `ExecStart=<python> -m glowl service run` and `Restart=on-failure`.
- [ ] **Step 2–4:** Run → FAIL, implement, run → PASS.
- [ ] **Step 5: Hardware spike (macOS, needs Braden's panel; old daemon paused with `pixel pause`):** `glowl service install`, then `glowl say hi`. Expected either text on panel (launchd has BLE → keep always-on) or a BLE permission error in `glowl service logs` (→ set `service.exit_after_idle_min = 15` as the macOS default in `config.DEFAULTS` when `sys.platform == "darwin"`, document spawn mode). Record the outcome in DEVICE_NOTES. `glowl service uninstall`; `pixel resume`.
- [ ] **Step 6:** Commit `feat: service install for launchd and systemd`.

### Task 11: Claude add-on (`glowl-claude`)

**Files:**
- Create: `addons/claude/pyproject.toml` (entry points `glowl.addons: claude = glowl_claude.addon:ClaudeAddon`, `glowl.cli: claude = glowl_claude.cli:register_cli`), `addons/claude/glowl_claude/{__init__,hook,sessions,tiles,keepawake,tint,addon,install,cli}.py`, `addons/claude/glowl_claude/skill/SKILL.md`, `addons/claude/README.md`, `tests/addons/test_claude.py`
- Source: `claude_pixel/hook.py`, `daemon.py` (`ColorWatcher`, `was_interrupted`, `load_sessions`, `apply_tints`, `keep_awake`, `status_key`), `render.py` Claude pieces, `common.py` (`tty_of`, `write_tty`, `tint_seq`, palette), current `~/.claude/skills/pixel/SKILL.md` (rewritten for `glowl` verbs, no personal names/paths).

**Interfaces:**
- Consumes: `AddonContext`, `Layer`, `glowl.render.fonts/gif`, `glowl.paths`.
- Produces:
  - `hook.main() -> int` — reads hook JSON on stdin, writes `paths.state_dir()/"claude"/"sessions"/<id>.json`; always returns 0; imports only stdlib + `glowl.paths`.
  - `ClaudeAddon` — each tick: load sessions, layer `Layer(name="claude", key=status_key, gif=gif_bytes(compose(sessions)), attention=any attention, active=any thinking/attention/done, priority=10)`; `None` when no sessions. Keep-awake (`caffeinate -s -w <pid>`, macOS only, config `keep_awake`, default true). Terminal tint config `terminal_tint`, default false.
  - `install.install(settings_path: Path = ~/.claude/settings.json) -> None` — backup to `settings.json.bak-glowl`, merge one hook entry per event (SessionStart, UserPromptSubmit, PreToolUse, PostToolUse, PermissionRequest, Notification, Stop, StopFailure, SessionEnd) running `<python> -m glowl_claude.hook`, timeout 5; removes old `claude_pixel/hook.py` entries; keeps all other hooks; copies skill to `~/.claude/skills/glowl/SKILL.md`. `uninstall()` reverses.
  - CLI: `glowl claude install|uninstall|status`.

- [ ] **Step 1: Failing tests:** `test_hook_prompt_sets_thinking`; `test_hook_permission_notification_sets_attention`; `test_hook_stop_sets_done_with_turn_secs`; `test_hook_session_end_removes_file`; `test_hook_under_150ms` (subprocess, median of 5); `test_addon_attention_layer`; `test_install_preserves_other_hooks` (fixture settings with afplay Stop hook + old claude_pixel hook → afplay kept, old removed, new added, backup exists); `test_core_does_not_import_claude` (grep `glowl/` for `glowl_claude|\.claude`).
- [ ] **Step 2–4:** Run → FAIL, implement, `pip install -e addons/claude`, run → PASS.
- [ ] **Step 5:** Commit `feat: Claude Code status add-on`.

### Task 12: macOS ambient-light add-on (`glowl-macos-light`)

**Files:** Create `addons/macos_light/pyproject.toml` (entry point `macos_light = glowl_macos_light.addon:MacLightAddon`), `addons/macos_light/glowl_macos_light/{__init__,ambient,addon}.py`, `addons/macos_light/README.md`, `tests/addons/test_macos_light.py`
- Source: `claude_pixel/ambient.py` (drop `mac_brightness`/ctypes — unused).

**Interfaces:**
- Produces: `ambient.ambient_lux() -> float | None`, `lux_x(lux) -> float`, `from_anchors(x, anchors) -> int`, `from_schedule(sched, now=None) -> int`, `target(cfg) -> tuple[int, str, float | None]`, `learn(cfg, level) -> str`. `MacLightAddon`: disabled (logs once) when `sys.platform != "darwin"`; every 30 s when `ctx.brightness_mode == "auto"` → `ctx.set_brightness(target)`; `on_manual_brightness(level)` → `learn` + `ctx.save_cfg()`. Anchors/schedule live in `addons.macos_light`.

- [ ] **Step 1: Failing tests:** `test_from_anchors_interpolates` (anchors `[[0.0,1],[1.0,70]]`, x 0.5 → 36 (rounded)); `test_learn_replaces_nearby_anchor` (monkeypatched lux); `test_addon_noop_off_macos` (monkeypatch platform).
- [ ] **Step 2–4:** Run → FAIL, implement, run → PASS.
- [ ] **Step 5:** Commit `feat: macOS ambient-light brightness add-on`.

### Task 13: Migration from claude_pixel

**Files:** Create `glowl/migrate.py`, `tests/test_migrate.py`, `tests/data/legacy_config.json` (shape of `~/.claude/pixel/config.json` with a fake address `00000000-0000-0000-0000-000000000000` and fake paths)

**Interfaces:**
- Produces `migrate(legacy_path: Path, dry_run: bool = False) -> dict` (returns summary) and CLI `glowl migrate [--from PATH] [--dry-run]`. Mapping:
  `address→device.address`; `brightness, brightness_mode→display.*`; `brightness_anchors, brightness_schedule→addons.macos_light.anchors/schedule`; `clock_style, clock_show_date→display.*`; `idle_mode→display.idle`; `clock_after_idle_min→display.idle_after_min`; `gallery_max_kb→gallery.max_kb`; `terminal_tint→addons.claude.terminal_tint`; `keep_awake_while_working→addons.claude.keep_awake`; `pinned` (`status→{"kind":"auto"}`; item files copied into `paths.pinned_dir()`, paths rewritten); `gallery_sig, gallery_slots, gallery_count→state.json`.

- [ ] **Step 1: Failing tests:** `test_migrate_maps_fields`; `test_migrate_status_becomes_auto`; `test_migrate_copies_pinned_items_and_keeps_hashes` (hash of copied file == legacy slot hash → `sync_gallery` on FakeDevice uploads nothing); `test_dry_run_writes_nothing`.
- [ ] **Step 2–4:** Run → FAIL, implement, run → PASS.
- [ ] **Step 5:** Commit `feat: migrate from claude_pixel config`.

### Task 14: Documentation, credits, repo hygiene

**Files:** Create `README.md` (owl logo from `docs/img/`, what it is, install `pipx install git+https://github.com/bradencook/glowl` + add-ons, `glowl setup`, 10 example commands, add-ons, credits link, "not affiliated with iPixel" disclaimer), `docs/cli.md`, `docs/api.md` (every endpoint, request/response examples, error codes), `docs/addons.md` (writing an add-on: entry points, `AddonContext`, example 20-line add-on), `docs/hardware-checklist.md` (manual release checks: setup, say, gallery 7 items rotates + survives unplug, custom clock, idle owl turns with Mac asleep, attention over pinned, off/on), `CLAUDE.md` (repo index per Braden's global conventions: commands, test command, critical rules — playlist not empty slot, render-only GIFs, no personal data; "read before you work on…" table → DEVICE_NOTES, api.md, addons.md), finalize `CREDITS.md` (pypixelcolor; ipixel-bridge — patterns: fake/demo panel, token auth, systemd; openipixelcolor & cagcoach docs — protocol references; sphings79 — ideas only), `tests/test_repo_hygiene.py`; Modify `docs/DEVICE_NOTES.md` (fix any stale `pixel` command names).

- [ ] **Step 1: Failing test** `test_no_personal_data_in_repo`: walk tracked files (`git ls-files`) excluding `.git`; assert none match the regex for a BLE UUID address other than the all-zero fixture, a macOS home-directory path, the work email, or the real panel's address prefix (patterns live in the test).
- [ ] **Step 2:** Run → FAIL if anything leaks (claude_pixel/ is untracked so it shouldn't); write docs; run full suite `.venv/bin/python -m pytest -q` → all PASS.
- [ ] **Step 3:** Commit `docs: README, CLI/API/add-on docs, credits, CLAUDE.md`.

### Task 15: Cutover on Braden's Mac (hardware, with Braden watching)

**Files:** Modify `~/.claude/settings.json` (via `glowl claude install`), remove `~/.local/bin/pixel`, remove `~/.claude/skills/pixel/`; delete `claude_pixel/` and `art/` from the working tree (art stays local outside the repo: move to `~/Documents/LED Display Art/`).

- [ ] **Step 1:** `pixel stop`; `pip install -e . -e addons/claude -e addons/macos_light`; `glowl migrate --dry-run` → review summary with Braden; `glowl migrate`.
- [ ] **Step 2:** `glowl claude install`; `glowl service install` (or spawn mode per Task 10); `glowl status` → `connected: true`, pinned/idle match the old setup.
- [ ] **Step 3:** Walk `docs/hardware-checklist.md` with Braden; expected: gallery does **not** re-upload (log shows no `send_gif` for slots), attention breaks through the pinned clock, custom clock correct.
- [ ] **Step 4:** Remove old wrapper/skill/dirs as listed; start a fresh Claude session and confirm the status tiles + `/glowl` skill work.
- [ ] **Step 5:** Commit `chore: remove legacy claude_pixel` (deletions only).

### Task 16: Publish

- [ ] **Step 1:** Braden creates empty public repo `bradencook/glowl` on GitHub (no README/license), or `brew install gh && gh auth login` then `gh repo create bradencook/glowl --public --source . --remote origin`.
- [ ] **Step 2:** `.venv/bin/python -m pytest -q` → all PASS (includes hygiene test); `git log --format='%an <%ae>' | sort -u` shows only the personal identity.
- [ ] **Step 3:** With Braden's go-ahead: `git remote add origin git@github.com:bradencook/glowl.git && git push -u origin main`.
- [ ] **Step 4:** Open upstream issues on lucagoc/pypixelcolor (playlist command / `show_slot(empty)` behaviour; `set_time` replies with device info) — draft text, Braden approves before posting.
