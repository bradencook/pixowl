# Web app UI: daisyUI components, a phone layout and a desktop layout

## Why

Braden (2026-12-14): the web app should feel smooth, have a mobile and a desktop version
without getting bloated, and use a standard component library instead of made-up styling. It runs
from a Raspberry Pi Zero 2 W at his dad's store.

## Decided with Braden

- **Tailwind CSS + daisyUI** (his pick, "A") on the existing Preact + htm app. Not React + MUI.
- Light and fast: the Pi only serves files; nothing is built on the Pi.

## Approaches

| | Trade-off |
|---|---|
| **Tailwind + daisyUI, built with Tailwind's standalone CLI (chosen)** | Standard, documented components (btn, card, tabs, dock, modal, range, toggle). One CSS file, built on a dev machine with no Node, committed. |
| React + MUI with Vite | The look and API Braden knows from work, but several times the download and a Node toolchain. |
| Keep the hand-written CSS | Smallest, but it's exactly the "made-up" styling he wants gone. |

## Design

- **Build:** `scripts/build-web-css.sh` downloads pinned releases of the Tailwind standalone CLI
  and `daisyui.mjs` into `.tools/` (git-ignored), and builds `pixowl/web/app/style.css`
  (minified, committed) from `pixowl/web/app/input.css`, scanning `app.js`. Run it after
  changing classes. Credits in CREDITS.md (both MIT).
- **Themes:** daisyUI `light`, with `dark` following the system setting. LED previews keep their black
  background and round dots in both.
- **Phone (< 1024 px):** a top bar (pixowl, connection badge), the screen's content, and a
  daisyUI `dock` at the bottom: Now · Saved · Message · Add. The Saved pick bar sits above the
  dock.
- **Desktop (≥ 1024 px):** two columns. Left, sticky: the "Showing now" card (big preview,
  status, what's taking turns) and a Panel card (brightness, lights on/off). Right: `tabs` for
  Saved · Message · Add, with a wider grid. No dock.
- **New controls** (things the API already does): brightness slider (`PUT /v1/brightness`),
  lights on/off (`PUT /v1/power`). On phones they're on the Now screen.
- Same screens, flows and API as today; routes stay `#/library`, `#/message`, `#/add` so the phone's
  Back button keeps working.

## My calls (flag if wrong)

- System light/dark rather than always dark.
- Brightness and on/off added, since they're one tap away on the panel's remote but weren't here.
- No clock-face picker in the web app yet: the Clock tile uses the default face (`pixowl clock --style N` sets it).

## Left to the builder

Exact spacing and sizes, icon glyphs (inline SVG, no icon font).
