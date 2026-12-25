"""Album cover → 32x32 GIF for the panel."""
from __future__ import annotations

import io
import urllib.request

from PIL import Image

from pixowl.render.gif import gif_bytes

MAX_BYTES = 2_000_000


def fetch(url: str) -> bytes:
    if not url.startswith("https://"):
        raise ValueError(f"not an https cover url: {url!r}")
    with urllib.request.urlopen(url, timeout=10) as r:
        return r.read(MAX_BYTES)


def cover_gif(data: bytes) -> bytes:
    img = Image.open(io.BytesIO(data)).convert("RGB").resize((32, 32), Image.Resampling.LANCZOS)
    return gif_bytes([img], 1000, colors=128)
