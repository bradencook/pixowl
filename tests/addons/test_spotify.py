import io
import logging
import sys

from PIL import Image

from pixowl_spotify import art, source
from pixowl_spotify.addon import PRIORITY, SpotifyAddon
from pixowl_spotify.source import Track


def jpeg(color=(200, 30, 30), size=640) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (size, size), color).save(b, "JPEG")
    return b.getvalue()


def test_parse_reads_a_playing_track():
    out = "spotify:track:1\thttps://i.scdn.co/image/abc\tSong\tBand\n"
    assert source.parse(out) == Track("spotify:track:1", "https://i.scdn.co/image/abc", "Song", "Band")


def test_parse_treats_empty_output_as_nothing_playing():
    assert source.parse("") is None
    assert source.parse("\n") is None


def test_the_script_never_launches_spotify():
    assert 'application "Spotify" is running' in source.SCRIPT


def test_cover_gif_is_a_32x32_gif_in_the_cover_colour():
    img = Image.open(io.BytesIO(art.cover_gif(jpeg((200, 30, 30)))))
    assert img.format == "GIF" and img.size == (32, 32)
    r, g, b = img.convert("RGB").getpixel((16, 16))
    assert r > 150 and g < 80 and b < 80


class Ctx:
    def __init__(self):
        self.cfg, self.layers = {}, []
        self.log = logging.getLogger("test")

    def set_layer(self, layer):
        self.layers.append(layer)


async def started(monkeypatch, tracks):
    monkeypatch.setattr(sys, "platform", "darwin")
    it = iter(tracks)
    monkeypatch.setattr(source, "now_playing", lambda: next(it))
    fetched = []
    monkeypatch.setattr(art, "fetch", lambda url: fetched.append(url) or jpeg())
    a, ctx = SpotifyAddon(), Ctx()
    await a.start(ctx)
    return a, ctx, fetched


SONG = Track("spotify:track:1", "https://i.scdn.co/image/a", "Song", "Band")
SAME_ALBUM = Track("spotify:track:2", "https://i.scdn.co/image/a", "Next", "Band")


async def test_a_playing_track_puts_its_cover_above_the_claude_tiles(monkeypatch):
    a, ctx, fetched = await started(monkeypatch, [SONG])
    await a.tick(100.0)
    layer = ctx.layers[-1]
    assert layer.name == "spotify" and layer.active and PRIORITY > 10
    assert fetched == ["https://i.scdn.co/image/a"]


async def test_pausing_takes_the_cover_off(monkeypatch):
    a, ctx, _ = await started(monkeypatch, [SONG, None])
    await a.tick(100.0)
    await a.tick(105.0)
    assert ctx.layers[-1] is None


async def test_the_next_song_on_the_same_album_does_not_resend(monkeypatch):
    a, ctx, fetched = await started(monkeypatch, [SONG, SAME_ALBUM])
    await a.tick(100.0)
    await a.tick(105.0)
    assert len(fetched) == 1 and ctx.layers[-1].key == ctx.layers[0].key


async def test_it_asks_spotify_at_most_every_two_seconds(monkeypatch):
    a, ctx, _ = await started(monkeypatch, [SONG])      # a second call would raise StopIteration
    await a.tick(100.0)
    await a.tick(101.0)
    assert len(ctx.layers) == 1


async def test_a_cover_that_fails_to_download_shows_nothing(monkeypatch):
    a, ctx, _ = await started(monkeypatch, [SONG])
    monkeypatch.setattr(art, "fetch", lambda url: (_ for _ in ()).throw(OSError("offline")))
    await a.tick(100.0)
    assert ctx.layers == [] or ctx.layers[-1] is None


async def test_it_stays_idle_off_macos(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(source, "now_playing", lambda: SONG)
    a, ctx = SpotifyAddon(), Ctx()
    await a.start(ctx)
    await a.tick(100.0)
    assert ctx.layers == []
