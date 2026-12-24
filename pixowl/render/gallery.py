"""Saved things taking turns on the panel. Each lives in a slot as a short GIF, and gets its
turn (about 30 s) by being listed several times in the playlist: the panel plays a slot once
per listing (DEVICE_NOTES "Playlist repeats"), so one loop is uploaded instead of thirty
seconds of copies."""
import hashlib
import json

from pixowl.render.gif import encode_hold, gif_bytes, load_frames

GALLERY_MAX_SLOTS = 29  # the panel has exactly 30 slots (31 is ignored); the owl lives in 30
OWL_SLOT = 30
VERIFIED_STORAGE_BYTES = 3_500_000
GALLERY_MAX_FRAMES = 180
GALLERY_ENCODER = "v10-loop"      # part of every item hash: bump to force re-upload
TURN_SECS = 30.0                  # how long each thing shows before the next
STILL_SECS = 10                   # a still's GIF holds this long (about 8 KB); the playlist repeats it
MIN_PLAY_SECS = 5.0               # the panel replays a shorter GIF until about this long has passed (DEVICE_NOTES)
MAX_PLAY_SECS = 30.0              # longest; a longer animation is sped up to fit
PLAYLIST_MAX_ENTRIES = 30         # the longest playlist verified on the panel


def item_hash(path, opts: list) -> str:
    with open(path, "rb") as f:
        return hashlib.sha1(f.read() + json.dumps(opts).encode()).hexdigest()[:16]


def gallery_gif(path, max_bytes=300_000, max_frames=GALLERY_MAX_FRAMES) -> tuple[bytes, float]:
    """The GIF to save in a slot, and how long the panel shows it per playlist entry. A still
    holds for STILL_SECS. An animation is one loop at its own speed; the panel itself replays a
    loop shorter than MIN_PLAY_SECS until that much time has passed, so nothing is written twice.
    max_bytes is not enforced for a single loop (it is part of the slot hash)."""
    frames, durs = load_frames(path)
    if all(f.tobytes() == frames[0].tobytes() for f in frames[1:]):     # one frame, or a still saved as two
        frames = frames[:1]
        n = STILL_SECS
        return encode_hold(frames * n, [1000] * n), float(n)
    while len(frames) > max_frames:
        frames = frames[::2]
        durs = [sum(durs[i:i + 2]) for i in range(0, len(durs), 2)]
    durs = [max(20, int(d)) for d in durs]
    loop_ms = sum(durs)
    if loop_ms > MAX_PLAY_SECS * 1000:
        durs = [max(20, int(d * MAX_PLAY_SECS * 1000 / loop_ms)) for d in durs]
        loop_ms = sum(durs)
    plays = max(1, -(-int(MIN_PLAY_SECS * 1000) // loop_ms))            # times the panel runs it per entry
    return gif_bytes(frames, durs, colors=96), plays * loop_ms / 1000


def playlist_entries(plays: list[tuple[int, float | None]], turn: float = TURN_SECS,
                     max_entries: int = PLAYLIST_MAX_ENTRIES) -> list[int]:
    """[(slot, seconds its GIF plays)] → the playlist: each slot listed enough times in a row to
    fill its turn. None for seconds means "once" (the owl). When that would make the playlist
    longer than the panel is known to take, the longest runs are shortened first, so turns get
    shorter rather than anything being left out."""
    counts = [1 if not secs else max(1, round(turn / secs)) for _, secs in plays]
    while sum(counts) > max_entries and max(counts) > 1:
        counts[counts.index(max(counts))] -= 1
    return [slot for (slot, _), n in zip(plays, counts) for _ in range(n)]
