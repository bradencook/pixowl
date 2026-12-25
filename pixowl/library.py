"""Everything people have saved to show on the panel (the web app's "Everything saved").

Pictures arrive from the browser as finished 32x32 frames (a PNG strip, one frame per 32 px);
pixowl encodes them with its own GIF encoder. Messages are drawn by pixowl.render.message.
Built-ins (owl, clock, effects) are always there and can't be deleted. Which of these are
stored in the panel's slots is the service's business; nobody using this sees slots.

Layout under `root`: index.json (newest last), items/<id>.gif (panel source and preview),
items/<id>.png (the uploaded strip, kept as the original), builtin/<id>.gif (effect sources)."""
from __future__ import annotations

import hashlib
import io
import json
import os
import secrets
import threading
import time
from pathlib import Path

from PIL import Image

from pixowl.render import H, W, clockface, effects, message, owl
from pixowl.render.gif import encode_hold, gif_bytes, load_frames

MAX_FRAMES = 120
MAX_ITEMS = 500
MAX_STRIP_BYTES = 4 * 1024 * 1024
MAX_NAME = 40
MIN_DELAY_MS, MAX_DELAY_MS = 20, 10_000

BUILTINS = ([{"id": "b-owl", "name": "Owl"}, {"id": "b-clock", "name": "Clock"}]
            + [{"id": f"b-{e}", "name": e.title()} for e in effects.EFFECTS])


def _name(name, default: str) -> str:
    name = " ".join(str(name or "").split())
    return (name or default)[:MAX_NAME]


def strip_from_file(path, fit: bool = False, knockout: bool = False, grid: bool = False) -> tuple[bytes, list[int]]:
    """Any image/GIF → (PNG strip of 32x32 frames, ms per frame): the same upload the web app
    sends, so the CLI works the same against a pixowl on another machine. Long animations are
    sampled down to MAX_FRAMES, keeping their running time."""
    frames, durs = load_frames(path, fit, knockout, grid)
    step = max(1, -(-len(frames) // MAX_FRAMES))
    frames, durs = frames[::step], [sum(durs[i:i + step]) for i in range(0, len(durs), step)]
    durs = [min(MAX_DELAY_MS, max(MIN_DELAY_MS, int(d))) for d in durs]
    sheet = Image.new("RGB", (W * len(frames), H))
    for i, f in enumerate(frames):
        sheet.paste(f, (i * W, 0))
    b = io.BytesIO()
    sheet.save(b, "PNG", optimize=True)
    return b.getvalue(), durs


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


class Library:
    def __init__(self, root: Path):
        self.root = Path(root)
        self._lock = threading.Lock()
        self._cache: dict[str, bytes] = {}
        self.clock_face = "custom"          # the clock_style; the panel's own faces (0-8) can't be previewed
        self.clock_picture = ""             # the saved picture the picture clock was set from
        self._clock_version = 0
        try:
            self._index: list[dict] = json.loads((self.root / "index.json").read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            self._index = []

    # ------------------------------------------------------------------ reading
    def items(self) -> list[dict]:
        """User items newest first, then the built-ins."""
        user = [dict(i, builtin=False) for i in reversed(self._index)]
        return user + [dict(b, kind="builtin", builtin=True) for b in BUILTINS]

    def get(self, item_id: str) -> dict:
        for i in self.items():
            if i["id"] == item_id:
                return i
        raise ValueError(f"no saved item {item_id!r}")

    def _file(self, item_id: str, ext: str) -> Path:
        return self.root / "items" / f"{item_id}.{ext}"

    def preview(self, item_id: str) -> bytes:
        """The 32x32 GIF the web app shows (for user items, exactly what goes to the panel)."""
        item = self.get(item_id)
        if not item["builtin"]:
            return self._file(item_id, "gif").read_bytes()
        face = self.clock_face if self.clock_face in clockface.FACES else "custom"
        pic = self.clock_image() if face == "picture" and item_id == "b-clock" else None
        if face == "picture" and pic is None:
            face = "custom"
        key = item_id
        if item_id == "b-clock":                 # this minute's time on the chosen face; older minutes dropped
            key = f"b-clock:{face}:{self.clock_picture if pic else ''}:{self._clock_version}:{int(time.time() // 60)}"
            for k in [k for k in self._cache if k.startswith("b-clock:") and k != key]:
                del self._cache[k]
        if key not in self._cache:
            if item_id == "b-owl":
                data = owl.owl_gif()
            elif item_id == "b-clock":
                data = encode_hold([clockface.FACES[face](time.time(), pic)] * 2, [500, 500])
            else:
                frames, ms = effects.effect_frames(item_id[2:])
                data = gif_bytes(frames, ms, colors=96)
            self._cache[key] = data
        return self._cache[key]

    def picture_image(self, item_id: str) -> Image.Image | None:
        """The first frame of a saved picture, or None if there's no such picture."""
        try:
            item = self.get(item_id) if item_id else None
        except (KeyError, ValueError):
            return None
        if not item or item["builtin"] or item.get("kind") != "picture":
            return None
        with Image.open(self._file(item_id, "gif")) as im:
            return im.convert("RGB")

    def set_clock_picture(self, item_id: str) -> None:
        """Give the picture clock its own copy of a saved picture, so deleting that picture later
        doesn't change the clock."""
        if self.picture_image(item_id) is None:
            raise ValueError("the picture clock needs one of your saved pictures")
        _write(self.root / "clock-picture.gif", self._file(item_id, "gif").read_bytes())
        self.clock_picture = item_id
        self._clock_version += 1

    def clock_image(self) -> Image.Image | None:
        """The picture clock's picture, or None if none was ever chosen."""
        path = self.root / "clock-picture.gif"
        if not path.exists():
            return None
        with Image.open(path) as im:
            return im.convert("RGB")

    def panel_file(self, item_id: str) -> Path | None:
        """The GIF to put in a panel slot; None for the owl (it has its own slot) and the clock
        (the panel draws it). Effect files are rewritten only when their bytes change, so their
        hash, and so their slot, stays put."""
        item = self.get(item_id)
        if item_id in ("b-owl", "b-clock"):
            return None
        if not item["builtin"]:
            return self._file(item_id, "gif")
        path = self.root / "builtin" / f"{item_id}.gif"
        data = self.preview(item_id)
        if not path.exists() or path.read_bytes() != data:
            _write(path, data)
        return path

    # ------------------------------------------------------------------ changing
    def _save_index(self) -> None:
        _write(self.root / "index.json", json.dumps(self._index, indent=1).encode())

    def _add(self, entry: dict, gif: bytes, png: bytes | None = None) -> dict:
        with self._lock:
            if len(self._index) >= MAX_ITEMS:
                raise ValueError(f"the library is full ({MAX_ITEMS} things); delete some first")
            item_id = secrets.token_hex(6)
            _write(self._file(item_id, "gif"), gif)
            if png is not None:
                _write(self._file(item_id, "png"), png)
            entry = {"id": item_id, "created": time.time(), **entry}
            self._index.append(entry)
            self._save_index()
        return dict(entry, builtin=False)

    def add_picture(self, name: str, strip_png: bytes, delays: list) -> dict:
        """strip_png: frames side by side, each 32x32. delays: ms per frame."""
        if len(strip_png) > MAX_STRIP_BYTES:
            raise ValueError("picture: the upload is too big")
        try:
            with Image.open(io.BytesIO(strip_png)) as im:
                if im.format != "PNG":
                    raise ValueError
                im.load()
                sheet = im.convert("RGB")
        except Exception:
            raise ValueError("picture: send the frames as a PNG strip") from None
        if sheet.height != H or sheet.width % W or not sheet.width:
            raise ValueError(f"picture: the strip must be 32 px high and a multiple of 32 px wide "
                             f"(got {sheet.width}x{sheet.height})")
        n = sheet.width // W
        if n > MAX_FRAMES:
            raise ValueError(f"picture: at most {MAX_FRAMES} frames (got {n})")
        try:
            delays = [int(d) for d in delays]
        except (TypeError, ValueError):
            raise ValueError("picture: delays must be numbers of milliseconds") from None
        if len(delays) != n or not all(MIN_DELAY_MS <= d <= MAX_DELAY_MS for d in delays):
            raise ValueError(f"picture: give {n} delays of {MIN_DELAY_MS}-{MAX_DELAY_MS} ms")
        sha = hashlib.sha1(sheet.tobytes() + json.dumps(delays).encode()).hexdigest()[:16]
        for i in self._index:                       # the same picture again: hand back the saved one
            if i.get("sha") == sha:
                return dict(i, builtin=False)
        frames = [sheet.crop((i * W, 0, i * W + W, H)) for i in range(n)]
        gif = encode_hold(frames * 2, [500, 500]) if n == 1 else gif_bytes(frames, delays, colors=96)
        return self._add({"kind": "picture", "name": _name(name, "Picture"), "frames": n, "sha": sha},
                         gif, strip_png)

    def add_message(self, text: str, color: str = "ffffff", style: str = "fit") -> dict:
        gif = message.message_gif(text, color, style)
        return self._add({"kind": "message", "name": _name(text, "Message"), "text": str(text),
                          "color": color, "style": style}, gif)

    def delete(self, item_id: str) -> None:
        if self.get(item_id)["builtin"]:
            raise ValueError("built-in things can't be deleted")
        with self._lock:
            self._index = [i for i in self._index if i["id"] != item_id]
            self._save_index()
            for ext in ("gif", "png"):
                self._file(item_id, ext).unlink(missing_ok=True)
