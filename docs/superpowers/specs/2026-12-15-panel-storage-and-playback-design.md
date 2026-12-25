# Panel storage, power-cut recovery and per-item playback — design

Date: 2026-12-15. Status: agreed with the owner in conversation; ready for a plan.

## Why

The panel now lives on a Pi Zero 2 W that runs pixowl as a systemd user service. Two things
bother the owner:

1. **Unplugging is messy.** After the panel loses power it plays every GIF still stored on it,
   including old ones from before the Pi (the panel used to be driven from a Mac), not what it
   was last asked to show. If only the panel is replugged while the Pi stays up, pixowl
   deliberately re-sends nothing, so the mess stays until someone changes the screen.
2. **Every item is stretched toward 30 s a turn.** When saved things take turns, each one is
   repeated/slowed to fill about 30 s. The owner wants to choose how many times a GIF loops
   per turn, and its speed, with a preview in the web app that matches the panel.

The owner's words: "everything on the web UI saved to the pi zero but as little as possible
saved on the panel", "showing what was last being shown is honestly a smoother way to go",
"maybe the user could decide how many times to loop the gif within the constraints".

## Goals

- The panel stores only the owl plus what is currently showing. Nothing stale.
- After a power cut the panel shows what it was last showing (for saved items), or the owl
  (for anything the panel can't replay on its own, like clocks), until pixowl reconnects and
  redraws.
- When the link comes back (panel replugged, or Pi rebooted) pixowl redraws the current screen
  without anyone touching it.
- Each saved item has playback settings: loops per turn (or Auto) and speed; stills have
  seconds on screen. Editable at any time from the web app, with a preview of exactly what the
  panel will play and a readout of the resulting seconds per turn.

## Non-goals

- A nicer "loading" screen. The owl is the loading screen for now; the owner wants to refine it
  later.
- Trimming a GIF to part of its frames.
- Changing the library's storage on the Pi (it already keeps everything).
- Store Wi-Fi / Tailscale (separate, pending on the owner).

## Anti-goals (would make this a failure even if it works)

- The panel ending up on a clock frozen at the wrong time after a power cut.
- Repeated Bluetooth-logo flashes or visible flicker in normal use (see DEVICE_NOTES: every
  reconnect and some commands show the logo).
- Re-uploading large GIFs over and over (BLE is ≈ 4.5–7 KB/s).
- Writing to slot 31+ or sending a playlist with an empty slot (both break the panel — CLAUDE.md
  rules and DEVICE_NOTES "Rotation").

## How it works today (for the builder)

- `pixowl/service.py` `_library_play`: one item not already in a slot → sent live to slot 0
  (`device.send_gif(data)`, one loop via `Library.preview`). Several items → each encoded by
  `render/gallery.py` `gallery_gif` to ≈ 30 s, saved into slots 1–29 (a cache keyed by
  `item_hash(path, opts)`; slots never deleted, only overwritten), then `play_slots([...])`.
- Owl: `ensure_owl` keeps it in slot 30 (`OWL_SLOT`); `show_idle("owl")` plays `[30]`.
- Clocks: custom/picture faces are a 30-minute GIF sent live to slot 0 every 10 min
  (`custom_clock`); built-in faces are a device mode (`device.clock`). Text (`say`, emoji) is a
  device mode. Effects, messages, add-on layers and overlays are live slot-0 GIFs.
- `GalleryMap` (state file `gallery_map`) is the only record of what's in each slot. The Pi's
  map currently lists slots 1–3 + owl; the physical panel holds more (Mac-era leftovers).
- `_connect_now`: after a *re*connect it logs "nothing re-sent" and returns; only the very first
  connect of the process clears `last_key` so the tick redraws.
- Pi unit (`pixowl/servicemgr.py`): `Restart=on-failure`, linger on, starts at boot (verified).
- Web app Add flow (`pixowl/web/app/app.js` `Add`, step 3) has a Speed row
  (Slower/Normal/Faster) that is baked into the saved strip's delays (`media.js`).

## Approaches considered

**Storage on the panel**

- **A. Panel stores only the owl; pixowl rotates items itself by sending each live on its
  turn.** Always the owl after a power cut; minimal storage. Costs constant BLE traffic and a
  5–10 s send per turn, and big animations must be trimmed to one loop.
- **B. Save the current set, delete everything else (picked by the owner).** The panel's stored
  playlist is exactly what's showing, so a power cut keeps showing it. Turns are smooth and
  nothing is re-sent while it runs. Clocks are the exception (below).

**Changed by the owner on 2026-12-24:** the Pi's panel should show just the owl after a power cut,
so A was built, as a setting (`[gallery] keep_on_panel = false`; on by default for computers that
sleep). A turn now costs 2–3 s of sending, not 5–10. The rest of this design isn't built.

**Per-item length**

- Seconds per turn (a duration slider) vs. **loops per turn (picked by the owner)**. Loops is
  what the owner asked for; seconds is shown as a readout.

**Preview**

- Client-side simulation in the browser vs. **the Pi renders the real panel GIF (my call)**, so
  the preview is byte-for-byte what gets uploaded, including frames dropped to fit limits.

## The design

### 1. Storage rule: the panel holds the owl + the current set

- **Saved-item screens** (a library pick of one or more items, owl included) are uploaded to
  slots and the stored playlist is set to exactly those slots. This now includes a **single
  item**: it goes into a slot instead of live slot 0, so it survives a power cut. A single item
  is encoded as one loop (it repeats forever on its own); its loop setting only applies when it
  takes turns. *Owner's decision:* picking one thing stays fast (≈ 8 s for Plasma); the cost,
  accepted, is a re-upload when that item joins or leaves a set (different encodings, different
  hashes).
- **After every successful library play, delete every slot in 1–29 that the current playlist
  doesn't use**, and drop it from `GalleryMap`. Same-content reuse still works within one
  change (an item staying in the pick keeps its slot), but nothing lingers once it leaves.
- **Switching to a live screen does not delete anything** (*owner's decision*). The saved set's
  slots stay until the next library play, so going back from a clock to the same set is one
  playlist command. Nothing plays them meanwhile: the stored playlist is the owl.
- **Everything else** (custom/picture clock, built-in clock, text, effects, messages, layers,
  `--for` overlays that replace a clock/idle screen) is live. Before the first such screen,
  pixowl makes the stored playlist `[30]` (owl) — only if it isn't already, tracked in state
  (`stored_playlist`), so switching clock → clock doesn't flash the owl. Overlays on top of a
  saved-item pin leave the stored playlist alone (a power cut returns to the pin — correct).
- Auto mode's base is the idle screen (owl or clock) → stored playlist `[30]`; add-on layers on
  top don't change it.
- **One-time cleanup:** on start-up, if state has no `panel_cleaned` marker, delete slots 1–29
  that `GalleryMap` doesn't account for (all of them, since the map can't know Mac-era
  contents), keep the owl, then set the marker. Pace deletes (one command each, ACKed).
- **Encoder tag:** item-hash inputs change (playback settings join the opts), so bump
  `GALLERY_ENCODER` deliberately (CLAUDE.md: hashes are a compatibility contract). Everything
  re-uploads once, which the cleanup makes moot anyway.

### 2. Redraw when the link comes back

- `_connect_now` clears `last_key` on reconnects too, so the next tick redraws the current
  screen. A reconnect after a mere range drop re-sends the same thing: harmless, and
  saved-item screens cost only a playlist command (their slots are already there).
- Keep "don't send `get device info` to check the link" (DEVICE_NOTES) — unchanged.
- Service unit: `Restart=always` (with `RestartSec=5`), in `servicemgr.py` and on the Pi.
  Re-run `pixowl service install` on the Pi (or edit the unit) and verify with a reboot and a
  `kill -9`.

### 3. Per-item playback settings

- Stored on the library item (Pi), e.g. `"playback": {"loops": "auto" | 1..N, "speed": 1.0}`
  and for stills `{"secs": S}`. Defaults keep today's behaviour: `loops: "auto"` (≈ 30 s),
  `speed: 1.0`, stills `secs: 30` (*my call: items nobody edits keep their length, apart from the Auto change below*).
- **Speed** is a multiplier on the GIF's own frame delays (preserves uneven timing). The UI
  shows it as frames per second based on the average delay. Frame delays never go below
  20 ms. For messages the slider can't go below 1.0 (text is never slower than written).
- **Loops** = the animation written N times into the GIF (the panel ignores the GIF loop count
  and holds a slot for the GIF's full play time — DEVICE_NOTES). **Auto repeats whole loops at
  the item's own speed, as many as fit in 30 s without going over (at least 1); it no longer
  stretches frame delays** (today's `min_tempo` slowdown goes). So the speed readout is always
  true. Side effect, accepted: some existing items that were stretched slower now play at their
  real speed (*my call, told to the owner*).
- **Max loops** = the largest N that fits all limits: ≤ 180 frames (`GALLERY_MAX_FRAMES`),
  ≤ the per-item size cap (`[gallery] max_kb`, default 300 KB), and ≤ the longest play time
  per slot (`GALLERY_MAX_SECS`; *builder: check whether 30 s is a hardware limit or just today's
  target — DEVICE_NOTES says dwell = GIF play time and to hold ~30 s you stretch frames; if
  nothing forbids longer, set a generous cap like 120 s and note it*). Size depends on the
  encoded bytes, so compute it by encoding (cache per item+settings).
- `gallery_gif` gains explicit `loops`/`speed` parameters; the hash opts include them.
- **API** (names are the builder's call; keep docs/api.md in step):
  - read an item's playback info for given settings → `{max_loops, secs_per_turn, frames,
    bytes, frames_dropped}`;
  - fetch the exact panel GIF for given settings (the preview);
  - save settings on the item. Saving re-plays the pin if the item is showing.
- **Web app:** an Edit/Playback panel per saved item in "Everything saved": the preview
  (`LedFrames` playing the Pi's GIF), a loops picker (Auto, 1..max), a speed slider with fps
  readout, and the line "3 loops · 12 s per turn". Stills show "seconds on screen". Previews
  refresh as controls change (debounced). The Add flow's step 3 Speed row is replaced by the
  same controls, saved as settings rather than baked into the strip (*my call: keeps one
  source of truth*). Rebuild `style.css` if classes change.

### 4. Hardware checks (before building on them)

Do these on the Pi's panel with the owner watching; record every result in
`docs/DEVICE_NOTES.md` (and retract anything wrong):

1. **H1 — does a live slot-0 send change the stored playlist?** `play_slots([30])`, then send a
   live GIF; owner unplugs/replugs. Owl → design holds. Anything else → clocks need another
   fallback (e.g. save one frame of the clock face to a slot), and the plan must change; stop
   and ask.
2. **H2 — what does a device-mode screen (built-in clock, text) leave stored?** DEVICE_NOTES
   says a power cycle after built-in clock returns to the saved playlist; confirm with `[30]`.
3. **H3 — deleting a slot that's empty, and deleting slots not in the playlist,** causes no
   visible change or error.
4. **H4 — how fast can the panel actually change frames?** Show a counter GIF at 20/40/60/100 ms
   delays; owner reports where it stops keeping up. Cap the speed slider there.
5. **H5 — a reconnect redraw** (panel replugged with the Pi up) comes back to the right screen
   within about a minute, with one logo flash.

## Constraints (from CLAUDE.md / DEVICE_NOTES)

- Slots 1–29 for items, owl in 30, never 31+. Playlists are explicit; never show an empty slot.
- Send GIFs we encoded (`pixowl.render.gif`), raw bytes. Private pypixelcolor use stays in
  `BleDevice`; everything else is tested against `FakeDevice` (which needs `delete_slot`
  tracking and a model of the stored playlist for tests).
- Public repo: no personal data. Full test suite before every commit. Credit borrowings.

## Left to the builder

- API route names and payload shapes; where max-loops results are cached.
- Exact UI layout of the playback panel (follow the existing daisyUI patterns in `app.js`).
- Debounce interval and how previews are cancelled when settings change quickly.
- How deletes are paced and retried; logging.
