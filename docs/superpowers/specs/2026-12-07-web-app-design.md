# pixowl web app (v1): design

## Why

A panel hangs at a flooring store, run by a Raspberry Pi **Zero W** (one core, 512 MB, Wi-Fi and
Bluetooth on one radio). Staff should be able to change what it shows from their phones without
learning anything: see what's showing, pick from everything saved, add a picture, write a message.
"Simplicity and ease of use is key so that it will actually get used."

## Goals

- **Showing now** first: what's on the panel, one thing or a cycle.
- **Everything saved** in one grid: pictures, messages and built-ins (owl, clock, effects). Tap to
  pick one or several; picked things take turns. Things people added can be deleted; built-ins can't.
- **Add a picture**: a short guide, then a fixed-square crop (drag and zoom), then clean-up
  (black out the background, boost colours, GIF speed), then a name and save. All of this runs in
  the browser. Only the finished 32×32 frames go to the Pi.
- **Write a message** with an exact preview. Short messages fit on the panel without scrolling,
  using smaller letters or several lines. Longer ones scroll. The CLI gets the same fitting
  (`pixowl say TEXT --fit`).
- Previews look like the panel: round LED dots (a CSS mask over a pixelated 32×32 image).
- The Pi stores everything people add. pixowl decides what lives in the panel's 29 slots. Nobody
  sees slots or storage.
- Little traffic: previews are the 32×32 GIFs themselves (0.2–40 KB). Uploads are a PNG strip of
  32×32 frames.

## Non-goals (v1)

- Accounts or per-person permissions. One shared link (with the API token when it's on a network).
- Scheduling ("show the sale on Saturdays").
- Lowercase letters on the panel: messages are drawn in capitals, and the preview shows exactly that.
- The clock inside a cycle. The panel's clock can't share a slot rotation, so it shows on its own.

## Anti-goals

- Anything that makes a shop worker think about slots, uploads, gallery vs playlist, or "modes".
- A build step or Node toolchain for a Python project.
- Heavy work on the Pi.

## Approaches considered

| | Trade-off |
|---|---|
| **Preact + htm vendored as one ~13 KB file, no build (chosen)** | Components for the dot preview, picker and cropper, with no toolchain. Braden agreed. |
| Plain JavaScript | No dependency, but state across picking, cropping and preview gets tangled. |
| React or Svelte with Vite | Best tooling, but needs Node to build, ships more code, and is overkill here. |

On the server, the existing aiohttp service serves the static files and a few new routes. There's
no second process, and the CLI and web share one service.

## Design

### Pieces

- `pixowl/render/message.py`: lays out and renders messages.
  - **Fonts**, in order: big (3×5 at 2×, 4 chars × 3 lines), medium (new 5×7, 5 × 4), small (3×5, 8 × 5).
  - **Fit:** the first font where word-wrapped lines fit; centred.
  - **Scroll:** big font, 1 px per frame.
  - **Colour:** a hex, or `rainbow` (per letter). At most 40 characters.
- `pixowl/library.py`: the saved things, under `state_dir/library/`.
  - `index.json` plus `items/<id>.gif` (our encoding; also the preview), and `<id>.png` (the uploaded strip, kept as the source).
  - Built-ins are virtual items (`b-owl`, `b-clock`, `b-<effect>`). Their previews are generated on demand and cached in memory.
- **Service:** a new pinned kind, `{"kind": "library", "items": [ids]}`.
  - Drawing it makes sure every picked item is in a panel slot, then plays exactly those slots. Clock alone: the panel clock. Owl: slot 30.
  - Slots work as a cache. An item already in a slot (same `item_hash`) is reused; otherwise it goes into a free slot, or replaces one the current pick doesn't use.
  - The pin is saved and the tick does the uploading, so the web request returns at once. `status.sending` reports progress.
  - Deleting an item drops it from the pick and frees its slot.
- **Messages:** a new overlay/mode op `message` (`{text, color, style: fit|scroll}`) for the CLI.
- **API** (all JSON, same auth and browser guard):
  - `GET /v1/library`
  - `GET /v1/library/{id}/preview` (GIF)
  - `POST /v1/library/pictures` `{name, strip_png_b64, delays}`
  - `POST /v1/library/messages` `{text, color, style}`
  - `POST /v1/message-preview` (GIF)
  - `DELETE /v1/library/{id}`
  - `PUT /v1/showing` `{items}`
  - Static app at `/` and `/app/…` with no auth: it holds no secrets.
- **Web app** (`pixowl/web/`): `index.html`, `app/*.js`, and `style.css`.
  - The browser decodes GIFs with our own small decoder, so it doesn't depend on browser support.
  - The page reads the token once from `#key=…` and keeps it in localStorage.
  - `pixowl web` prints the link.

### Decided with Braden

- Browser-side processing to the final 32×32, with minimum traffic.
- Store everything on the Pi; pixowl manages the panel.
- Deletable user items.
- Round-dot previews.
- Guide, crop with a fixed square, background knockout.
- Preact + htm.
- Message fitting in the CLI too.

### My calls (flag if wrong)

- The Pi encodes the panel GIFs from the browser's frames, so there's one encoder (a repo rule).
- Capitals only in v1.
- The clock shows alone.
- Max 40 characters per message.
- Max 29 items in a cycle.
- After testing (a single pick took almost a minute): a single new thing goes up as one loop
  (like the CLI), not as a 30 s slot file. "Showing now" only appears once the panel confirmed; until
  then the app says "Getting it ready…" with progress and time left.
- Slots are a cache, so `pixowl mode gallery` (play everything saved on the panel) also plays what
  the web app sent there.

## Left to the builder

Exact styling, upload frame cap (120 frames, sampled), knockout working resolution.
