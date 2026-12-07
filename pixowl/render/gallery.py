"""Gallery items: each fills ~30 s of the panel's own slot rotation (a GIF slot is held for
its full play time; the GIF loop count is ignored)."""
import hashlib
import io
import json

from PIL import Image

from pixowl.render.gif import encode_hold, gif_bytes, load_frames

GALLERY_MAX_SLOTS = 29  # the panel has exactly 30 slots (31 is ignored); the owl lives in 30
OWL_SLOT = 30
VERIFIED_STORAGE_BYTES = 3_500_000
GALLERY_MAX_SECS = 30.0
GALLERY_MAX_FRAMES = 180
GALLERY_ENCODER = "v8-30s-180f"   # part of every item hash: bump to force re-upload


def item_hash(path, opts: list) -> str:
    with open(path, "rb") as f:
        return hashlib.sha1(f.read() + json.dumps(opts).encode()).hexdigest()[:16]


def gallery_gif(path, secs=30, fit=False, knockout=False, max_bytes=150_000, max_frames=GALLERY_MAX_FRAMES,
                tempo=1.0, min_tempo=0.3) -> tuple[bytes, float]:
    """Still → `secs` one-second frames. Animation → whole loops repeated to fill `secs`
    (fewer if over max_bytes/max_frames), then stretched toward `secs` but never slower than
    min_tempo. tempo < 1 plays animations slower. Returns (bytes, seconds on screen)."""
    frames, durs = load_frames(path, fit, knockout)
    secs = min(secs, GALLERY_MAX_SECS)
    if len(frames) == 1:
        n = max(2, min(max_frames, int(secs)))
        return encode_hold(frames * n, [1000] * n), float(n)
    while len(frames) > max_frames:
        frames = frames[::2]
        durs = [sum(durs[i:i + 2]) for i in range(0, len(durs), 2)]
    durs = [max(20, int(round(d / tempo))) for d in durs]
    loop_ms = sum(durs)
    if loop_ms > secs * 1000:
        durs = [max(20, int(d * secs * 1000 / loop_ms)) for d in durs]
        loop_ms = sum(durs)
    reps = max(1, int(secs * 1000 // loop_ms))
    while True:
        data = gif_bytes(frames * reps, durs * reps, colors=96)
        n = Image.open(io.BytesIO(data)).n_frames
        if (len(data) <= max_bytes and n <= max_frames) or reps == 1:
            total = reps * loop_ms
            k = min(secs * 1000 / total, tempo / min_tempo, GALLERY_MAX_SECS * 1000 * 0.995 / total)
            if k > 1.05:
                durs = [int(round(d * k)) for d in durs]
                data = gif_bytes(frames * reps, durs * reps, colors=96)
                total *= k
            return data, total / 1000
        reps = max(1, min(int(reps * max_bytes / len(data)), int(reps * max_frames / n)))
