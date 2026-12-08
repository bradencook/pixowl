# pixowl HTTP API

The service listens on `http://127.0.0.1:7695` (`[api]` in config.toml). Everything the CLI
does goes through this API, so a web app or script can do the same. Bodies and responses are
JSON. The Python client is `pixowl.client.Client`.

## Security

- By default it binds to loopback only.
- To listen on a network (`host = "0.0.0.0"`), set `api.token`. The service refuses to start
  on a non-loopback host without one. Every request must then send
  `Authorization: Bearer <token>`.
- Browser protection: without a token, the `Host` header must be `127.0.0.1`, `localhost` or
  `[::1]`; a request carrying an `Origin` header must come from the service's own origin
  (`403` otherwise); request bodies must be `application/json` (`415` otherwise). This stops
  web pages from driving your panel through your browser.
- File **paths** are accepted only from the same machine. Remote callers upload images as
  base64 (`image_b64` + `filename`, at most 20 MB).

## Errors

| Status | Body | Meaning |
|---|---|---|
| 400 | `{"error": "…"}` | Bad input: unknown op/kind, invalid image, value out of range, bad JSON. |
| 403 | `{"error": "…"}` | Cross-site browser request, or a non-loopback `Host` without a token. |
| 415 | `{"error": "send the body as application/json"}` | Body sent with another content type. |
| 401 | `{"error": "missing or wrong token"}` | Token configured and not sent or wrong. |
| 409 | `{"error": "paused"}` | `pixowl service pause` is active; resume first. |
| 503 | `{"error": "panel not reachable"}` | Bluetooth connect failed (panel off, out of range, or held by the phone app). |
| 500 | `{"error": "internal error; see `pixowl service logs`"}` | A bug; the log has the details. |

## Endpoints

### `GET /v1/status`

```json
{
  "connected": true, "paused": false,
  "screen": "idle", "showing": "owl", "power": "on", "link_dropped_at": null,
  "pinned": {"kind": "auto"},
  "idle": "owl", "clock_style": 1,
  "brightness": 20, "brightness_mode": "manual",
  "address": "…", "error": "", "warnings": [],
  "addons": {"claude": "ok"}, "addon_errors": {},
  "gallery_count": 7
}
```
`screen` is one of `attention`, `overlay`, `pinned`, `layer`, `idle`, or `null` before the
first draw.

`link_dropped_at` (Unix time) is set when the Bluetooth link dropped on its own (panel unplugged,
out of range, host asleep). The panel can't report what it did meanwhile, so until pixowl draws
something new, `showing` is `null` and `power` is `"unknown"`. pixowl doesn't reconnect just to
re-send what it last sent: it reconnects for the next command or screen change, and sends only that.

`GET /v1/status?check=1` first reads a value from the panel's Bluetooth chip (no command, since
those blink the Bluetooth logo) and waits up to 3 s for the answer (`pixowl status` does this). `link_checked_at` is when it last answered. No answer counts as
a dropped link. The check never connects (that would flash the Bluetooth logo), and while
something is being sent it is skipped, since the link is evidently working.

### `POST /v1/overlay`: a short moment, then back

```json
{"op": "say", "text": "lunch is here", "color": "ff8800", "rainbow": 0, "anim": "scroll_left", "secs": 8}
{"op": "emoji", "text": "🎉", "secs": 6}
{"op": "show", "image_b64": "R0lGOD…", "filename": "cat.gif", "fit": "crop", "knockout": true, "secs": 10}
{"op": "effect", "name": "fire", "secs": 10}
{"op": "clock", "style": 3, "secs": 15}
```
`secs` defaults to 8. Returns `{"ok": true}`.

### `PUT /v1/mode`: pin what the panel shows

```json
{"kind": "auto"}
{"kind": "clock", "style": "custom"}
{"kind": "show", "image_b64": "…", "filename": "logo.png", "knockout": false, "fit": "crop"}
{"kind": "gallery", "uploads": [{"image_b64": "…", "filename": "a.gif"}], "every": 30,
 "shuffle": false, "knockout": false, "fit": "crop", "tempo": 1.0, "add": false}
{"kind": "playlist", "items": ["/local/path/a.gif"], "every": 30}
{"kind": "effect", "name": "plasma"}
{"kind": "say", "text": "OPEN", "color": "28e678"}
{"kind": "emoji", "text": "🦉"}
{"kind": "owl"}
```
Returns `{"ok": true, "applied": true}`. `applied` is `false` when the mode was saved but the
panel was unreachable. It is applied on reconnect.

### `PUT /v1/idle`
`{"kind": "owl" | "clock" | "gallery", "after_min": 10}`. Either key may be left out; `after_min` is 0-1440.

### `PUT /v1/clock-style`
`{"style": 0-8 | "custom"}`

### `PUT /v1/brightness`
`{"level": 0-100}` and/or `{"mode": "auto" | "manual"}`

### `GET /v1/gallery`
`{"items": [{"slot": 1, "name": "cat.gif"}, {"slot": 4, "name": null}]}`. Slots can have gaps;
`name` is null for images saved by an older pixowl.

### `POST /v1/gallery/remove`
`{"slots": [2, 5]}`. Deletes those slots and keeps the rest playing. 400 if a slot isn't in the
gallery. To add, use `PUT /v1/mode` with `"kind": "gallery", "add": true`.

### Live drawing: `POST /v1/live`, `/v1/live/pixels`, `/v1/live/stop`
For games and other real-time drawing. `{"owner": "snake"}` takes the screen (starting from
black); background screens wait. `{"owner": "snake", "pixels": [[x, y, "ff0000"], ...]}` sets up
to 256 pixels (`"000000"` turns one off; an empty list keeps the session alive). The panel takes
≈ 33 pixels/s, so send only what changed. `{"owner": "snake"}` to `/v1/live/stop` hands the
panel back. A session that sends nothing for 10 s is ended. 409 if someone else owns it.

### `PUT /v1/power`
`{"on": true | false}`

### `POST /v1/layers/{name}` / `DELETE /v1/layers/{name}`

For external tools that want a live layer without writing an add-on:

```json
{"gif_b64": "…32x32 GIF…", "key": "build-42", "attention": false, "active": true, "priority": 0}
```
`key` identifies the content (same key = no re-send). Active layers show in `auto` mode;
`attention` layers break through anything pinned. Higher `priority` wins.

### Web app

`GET /` serves the web app and `GET /app/…` its files. These need no token (they hold no
secrets); everything below does, like the rest of the API.

- `GET /v1/library`: `{"items": [...], "showing": [ids], "pending": null | {"items": [ids], "sending": …},
  "sending": {"done": 1, "total": 3, "eta_s": 40} | null, "showing_text": "…", "connected": true,
  "paused": false, "power": "on"}`. `showing` only lists a pick once the panel has confirmed it;
  until then it is `pending`, with upload progress (`eta_s` is null while files are prepared). Items are
  `{"id", "kind": "picture" | "message" | "builtin", "name", "builtin"}`; user items come newest
  first, then the built-ins `b-owl`, `b-clock` and `b-<effect>`. `showing` lists item ids, also
  when the owl, clock or an effect is up for another reason.
- `GET /v1/library/{id}/preview`: the 32×32 GIF (for user items, exactly what goes to the panel).
  404 for unknown ids.
- `POST /v1/library/pictures`: `{"name": "Biscuit", "strip_png_b64": "…", "delays": [100, …]}`.
  The frames are 32×32 side by side in one PNG (at most 120); a delay in ms per frame (20-10000).
  The browser does the decoding, cropping and clean-up; pixowl encodes the GIF. Returns `{"item": …}`.
- `POST /v1/library/messages`: `{"text": "HALF OFF RUGS", "color": "ffc800" | "rainbow", "style": "fit" | "scroll"}`.
- `POST /v1/message-preview`: same body; returns the GIF and an `X-Pixowl-Style` header saying
  whether it sits still (`fit`) or had to scroll.
- `DELETE /v1/library/{id}`: deletes something people added (400 for built-ins). If it was
  showing, it leaves the cycle; the last one going unpins.
- `PUT /v1/showing`: `{"items": [ids]}`. One shows on its own: played from its saved slot if it
  has one, else sent as a single loop (seconds, like `pixowl show`). Several take turns: each is
  saved on the panel holding about 30 s of play, so the first time is slower (a 158 KB fire
  took 23 s) and later picks of the same things are instant. The clock only shows on its own; at most 29 at once (plus the owl).
  Returns at once; uploads happen in the background and `sending` reports them. Same as
  `PUT /v1/mode` with `{"kind": "library", "items": [...]}`, which waits for the panel.

Overlays and modes also take `{"op"/"kind": "message", "text", "color", "style"}`: pixowl's own
drawing of a message (`pixowl say --fit`).

### `POST /v1/service/{pause|resume|stop}`

`pause` releases Bluetooth (the phone app can connect); `resume` takes it back; `stop` exits.
