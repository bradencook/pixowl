import io

import pytest
from PIL import Image

from pixowl.library import Library, MAX_FRAMES


def strip(colours) -> bytes:
    im = Image.new("RGB", (32 * len(colours), 32))
    for i, c in enumerate(colours):
        im.paste(c, (i * 32, 0, i * 32 + 32, 32))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


@pytest.fixture
def lib(tmp_path):
    return Library(tmp_path / "library")


def test_builtins_are_always_there_and_cannot_be_deleted(lib):
    ids = [i["id"] for i in lib.items()]
    assert "b-owl" in ids and "b-clock" in ids and "b-fire" in ids
    assert all(i["builtin"] for i in lib.items())
    with pytest.raises(ValueError):
        lib.delete("b-owl")


def test_a_still_picture_is_saved_and_previews_as_a_32x32_gif(lib):
    item = lib.add_picture("Biscuit", strip([(200, 40, 0)]), [1000])
    assert item["kind"] == "picture" and item["name"] == "Biscuit" and not item["builtin"]
    with Image.open(io.BytesIO(lib.preview(item["id"]))) as im:
        assert im.format == "GIF" and im.size == (32, 32)
        assert im.convert("RGB").getpixel((5, 5)) == (200, 40, 0)
    assert lib.items()[0]["id"] == item["id"]           # newest first, before the built-ins


def test_an_animation_keeps_its_frames_and_timing(lib):
    item = lib.add_picture("Blink", strip([(255, 0, 0), (0, 255, 0), (0, 0, 255)]), [100, 200, 300])
    assert item["frames"] == 3
    with Image.open(io.BytesIO(lib.preview(item["id"]))) as im:
        assert im.n_frames == 3
        durs = []
        for i in range(3):
            im.seek(i)
            durs.append(im.info["duration"])
    assert durs == [100, 200, 300]


def test_saved_things_survive_a_restart(lib, tmp_path):
    a = lib.add_picture("A", strip([(9, 9, 9)]), [1000])
    m = lib.add_message("HALF OFF RUGS", "ffc800", "fit")
    again = Library(tmp_path / "library")
    assert [i["id"] for i in again.items()][:2] == [m["id"], a["id"]]
    assert again.get(m["id"])["text"] == "HALF OFF RUGS"


def test_a_message_is_saved_with_its_exact_picture(lib):
    from pixowl.render import message
    m = lib.add_message("open", "28e678", "fit")
    assert m["kind"] == "message" and m["name"] == "open" and m["style"] == "fit"
    assert lib.preview(m["id"]) == message.message_gif("open", "28e678", "fit")


def test_deleting_removes_the_files(lib, tmp_path):
    a = lib.add_picture("A", strip([(9, 9, 9)]), [1000])
    path = lib.panel_file(a["id"])
    assert path.exists()
    lib.delete(a["id"])
    assert not path.exists() and a["id"] not in [i["id"] for i in lib.items()]
    with pytest.raises(ValueError):
        lib.get(a["id"])


@pytest.mark.parametrize("data,delays,why", [
    (b"not a png", [100], "PNG"),
    (strip([(1, 1, 1)])[:40], [100], "PNG"),
    (strip([(1, 1, 1), (2, 2, 2)]), [100], "delays"),
    (strip([(1, 1, 1)] * (MAX_FRAMES + 1)), [100] * (MAX_FRAMES + 1), "frames"),
    (strip([(1, 1, 1)]), [5], "delays"),
])
def test_bad_uploads_are_refused(lib, data, delays, why):
    with pytest.raises(ValueError, match=why):
        lib.add_picture("x", data, delays)


def test_a_strip_that_is_not_32_high_is_refused(lib):
    b = io.BytesIO()
    Image.new("RGB", (64, 40)).save(b, "PNG")
    with pytest.raises(ValueError, match="32"):
        lib.add_picture("x", b.getvalue(), [100, 100])


def test_names_are_tidied(lib):
    assert lib.add_picture("   ", strip([(1, 1, 1)]), [100])["name"] == "Picture"
    assert len(lib.add_picture("n" * 200, strip([(2, 2, 2)]), [100])["name"]) == 40


def test_builtin_previews_and_panel_files(lib):
    for bid in ("b-owl", "b-clock", "b-plasma"):
        with Image.open(io.BytesIO(lib.preview(bid))) as im:
            assert im.size == (32, 32)
    p1 = lib.panel_file("b-plasma")
    first = p1.read_bytes()
    assert lib.panel_file("b-plasma").read_bytes() == first     # stable: same hash, no re-upload
    assert lib.panel_file("b-owl") is None and lib.panel_file("b-clock") is None


def test_unknown_ids_are_refused(lib):
    with pytest.raises(ValueError):
        lib.preview("nope")


def test_the_same_picture_twice_is_found_not_saved_again(lib):
    a = lib.add_picture("Biscuit", strip([(200, 40, 0)]), [1000])
    b = lib.add_picture("Other name", strip([(200, 40, 0)]), [1000])
    assert b["id"] == a["id"] and b["name"] == "Biscuit"
    assert len([i for i in lib.items() if not i["builtin"]]) == 1


def test_strip_from_file_gives_the_upload_the_web_app_sends(lib, tmp_path):
    from pixowl.library import strip_from_file
    src = tmp_path / "anim.gif"
    frames = [Image.new("RGB", (64, 64), c) for c in ((255, 0, 0), (0, 0, 255))]
    frames[0].save(src, save_all=True, append_images=frames[1:], duration=[200, 300], loop=0)
    png, delays = strip_from_file(src)
    assert delays == [200, 300]
    item = lib.add_picture("anim", png, delays)
    assert item["frames"] == 2


def test_strip_from_file_samples_long_animations_down_to_the_frame_cap(tmp_path):
    from pixowl.library import strip_from_file
    src = tmp_path / "long.gif"
    frames = [Image.new("RGB", (32, 32), (i, 0, 0)) for i in range(MAX_FRAMES * 2 + 10)]
    frames[0].save(src, save_all=True, append_images=frames[1:], duration=40, loop=0)
    png, delays = strip_from_file(src)
    assert len(delays) <= MAX_FRAMES
    with Image.open(io.BytesIO(png)) as im:
        assert im.size == (32 * len(delays), 32)


def test_clock_preview_follows_the_chosen_face(tmp_path):
    lib = Library(tmp_path)
    plain = lib.preview("b-clock")
    b = io.BytesIO(); Image.new("RGB", (32, 32), (255, 255, 255)).save(b, "PNG")
    import base64
    item = lib.add_picture("dog", b.getvalue(), [1000])
    lib.clock_face = "picture"
    lib.set_clock_picture(item["id"])
    assert lib.preview("b-clock") != plain


def test_clock_preview_shows_the_current_minute(tmp_path, monkeypatch):
    from pixowl import library as libmod
    lib = Library(tmp_path)
    monkeypatch.setattr(libmod.time, "time", lambda: 1_800_000_000.0)
    a = lib.preview("b-clock")
    monkeypatch.setattr(libmod.time, "time", lambda: 1_800_000_060.0)
    assert lib.preview("b-clock") != a
    assert len([k for k in lib._cache if k.startswith("b-clock")]) == 1   # old minutes aren't kept
