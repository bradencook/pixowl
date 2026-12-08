import asyncio
import pytest
from PIL import Image

from pixowl import config, lock
from pixowl.device import DeviceError, FakeDevice
from pixowl.render.gallery import OWL_SLOT
from pixowl.screen import Layer
from pixowl.service import Service, ServicePaused


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def png(path, color):
    Image.new("RGB", (32, 32), color).save(path)
    return str(path)


@pytest.fixture
def svc(tmp_home):
    cfg = config.load_config()
    cfg["device"]["address"] = "00000000-0000-0000-0000-000000000000"
    dev = FakeDevice()
    return Service(cfg, {}, dev, clock=Clock())


async def test_gallery_uses_playlist_not_empty_slot(svc, tmp_path):
    files = [png(tmp_path / f"{i}.png", (40 * i, 10, 10)) for i in range(1, 4)]
    assert await svc.set_mode({"kind": "gallery", "items": files, "every": 30})
    assert ("play_slots", ([1, 2, 3],)) in svc.device.calls
    assert sorted(svc.device.slots) == [1, 2, 3]


async def test_gallery_reupload_only_changed(svc, tmp_path):
    files = [png(tmp_path / f"{i}.png", (40 * i, 10, 10)) for i in range(1, 4)]
    await svc.set_mode({"kind": "gallery", "items": files, "every": 30})
    png(tmp_path / "2.png", (1, 200, 1))
    before = svc.device.names().count("send_gif")
    await svc.set_mode({"kind": "gallery", "items": files, "every": 30})
    assert svc.device.names().count("send_gif") - before == 1


async def test_gallery_rejects_30_items(svc, tmp_path):
    f = png(tmp_path / "a.png", (9, 9, 9))
    with pytest.raises(ValueError):
        await svc.set_mode({"kind": "gallery", "items": [f] * 30})


async def test_gallery_warns_over_verified_storage(svc, tmp_path, monkeypatch):
    import pixowl.service as s
    monkeypatch.setattr(s, "VERIFIED_STORAGE_BYTES", 10)
    await svc.set_mode({"kind": "gallery", "items": [png(tmp_path / "a.png", (9, 99, 9))]})
    assert any("3.5 MB" in w or "verified" in w for w in svc.status()["warnings"])
    assert 1 in svc.device.slots


async def test_attention_layer_interrupts_pinned_then_restores_gallery(svc, tmp_path):
    await svc.set_mode({"kind": "gallery", "items": [png(tmp_path / "a.png", (90, 9, 9))]})
    plays = svc.device.names().count("play_slots")
    svc.set_layer("claude", Layer("claude", "k1", b"GIF89a-attn", attention=True))
    await svc.tick()
    assert svc.device.last_gif == b"GIF89a-attn"
    svc.set_layer("claude", None)
    await svc.tick()
    assert svc.device.names().count("play_slots") == plays + 1


async def test_custom_clock_refreshes_every_10_min(svc):
    svc.set_clock_style("custom")
    await svc.set_mode({"kind": "clock"})
    n = svc.device.names().count("send_gif")
    svc.clock.t += 601
    await svc.tick()
    assert svc.device.names().count("send_gif") == n + 1


async def test_idle_owl_uploads_once_and_plays_owl_slot(svc):
    await svc.tick()
    svc.last_key = None
    await svc.tick()
    assert [c for c in svc.device.calls if c[0] == "send_gif" and c[1][1] == OWL_SLOT].__len__() == 1
    assert svc.device.names().count("play_slots") == 2
    assert ("play_slots", ([OWL_SLOT],)) in svc.device.calls


async def test_unreachable_panel_overlay_raises(svc):
    svc.device.fail_connect = True
    with pytest.raises(DeviceError):
        await svc.overlay("say", {"text": "hi"}, 5)


async def test_paused_overlay_raises(svc):
    await svc.pause()
    with pytest.raises(ServicePaused):
        await svc.overlay("say", {"text": "hi"}, 5)


async def test_no_address_status_message(tmp_home):
    s = Service(config.load_config(), {}, FakeDevice(), clock=Clock())
    assert s.status()["error"] == "no panel configured — run pixowl setup"


async def test_config_error_surfaces_in_status(tmp_home):
    cfg = config.load_config()
    cfg["device"]["address"] = "x"
    cfg["_error"] = "config.toml: bad thing"
    s = Service(cfg, {}, FakeDevice(), clock=Clock())
    assert "bad thing" in s.status()["error"]


def test_second_instance_refused(tmp_home):
    first = lock.single_instance()
    assert first is not None
    assert lock.single_instance() is None
    first.release()


async def test_spawn_mode_exit_swaps_custom_clock(svc):
    svc.set_clock_style("custom")
    await svc.set_mode({"kind": "clock"})
    await svc.prepare_exit()
    assert svc.device.calls[-1][0] == "clock" and svc.device.calls[-1][1][0] == 1


async def test_show_rejects_bad_file(svc, tmp_path):
    p = tmp_path / "x.gif"; p.write_text("nope")
    from pixowl.render.gif import InvalidImage
    with pytest.raises(InvalidImage):
        await svc.overlay("show", {"path": str(p)}, 5)
    assert "send_gif" not in svc.device.names()


async def test_owl_reuploads_when_owl_slot_moves(svc):
    from pixowl.render import owl
    import hashlib
    svc.state["owl_hash"] = hashlib.sha1(owl.owl_gif()).hexdigest()[:16]  # hash from the slot-31 era
    await svc.tick()
    assert [c for c in svc.device.calls if c[0] == "send_gif" and c[1][1] == OWL_SLOT]


async def test_paused_service_never_reconnects(svc):
    """Pause hands Bluetooth to someone else: add-ons (e.g. auto-brightness) must not grab it back."""
    await svc.device.connect()
    await svc.pause()
    await svc.apply_brightness(40)
    assert await svc._ensure_connected() is False
    await svc.tick()
    assert not svc.device.connected


class SlowDevice(FakeDevice):
    """Every operation takes a while; records how many overlap."""

    def __init__(self):
        super().__init__()
        self.inflight = self.max_inflight = 0

    def __getattribute__(self, name):
        attr = super().__getattribute__(name)
        if name in ("connect", "send_gif", "play_slots", "text", "brightness", "delete_slot", "clock", "send_raw"):
            async def slow(*a, **kw):
                self.inflight += 1
                self.max_inflight = max(self.max_inflight, self.inflight)
                try:
                    await asyncio.sleep(0.05)
                    return await attr(*a, **kw)
                finally:
                    self.inflight -= 1
            return slow
        return attr


async def test_commands_and_tick_never_overlap_on_the_device(tmp_home, tmp_path):
    cfg = config.load_config()
    cfg["device"]["address"] = "00000000-0000-0000-0000-000000000000"
    dev = SlowDevice()
    svc = Service(cfg, {}, dev, clock=Clock())
    files = [png(tmp_path / f"{i}.png", (40 * i, 10, 10)) for i in range(1, 4)]

    async def ticker():
        for _ in range(40):
            await svc.tick()
            await asyncio.sleep(0.01)

    await asyncio.gather(svc.set_mode({"kind": "gallery", "items": files, "every": 30}), ticker(),
                         svc.overlay("say", {"text": "hi"}, 5))
    assert dev.max_inflight == 1
    uploads = [c for c in dev.calls if c[0] == "send_gif" and c[1][1] in (1, 2, 3)]
    assert sorted(u[1][1] for u in uploads) == [1, 2, 3]          # each slot exactly once
    assert dev.names().count("text") == 1


async def test_broken_pinned_file_does_not_wedge_the_loop(svc, tmp_path):
    """A pinned image that fails to decode is reported once, not retried 4x a second forever."""
    bad = tmp_path / "bad.gif"
    bad.write_bytes(b"GIF89a" + b"\x00" * 40)
    svc.cfg["pinned"] = {"kind": "show", "path": str(bad)}
    await svc.tick()
    n = len(svc.device.calls)
    await svc.tick(); await svc.tick()
    assert len(svc.device.calls) == n
    assert any("bad.gif" in w for w in svc.status()["warnings"])


async def test_gallery_encoding_does_not_block_the_event_loop(svc, tmp_path, monkeypatch):
    import time as _t
    import pixowl.service as s
    real = s.gallery_gif
    def slow(*a, **kw):
        _t.sleep(0.3)
        return real(*a, **kw)
    monkeypatch.setattr(s, "gallery_gif", slow)
    beats = []
    async def heartbeat():
        for _ in range(30):
            beats.append(_t.monotonic()); await asyncio.sleep(0.03)
    f = png(tmp_path / "a.png", (9, 9, 200))
    hb = asyncio.create_task(heartbeat())
    await asyncio.sleep(0.05)
    await svc.set_mode({"kind": "gallery", "items": [f]})
    await hb
    gaps = [b - a for a, b in zip(beats, beats[1:])]
    assert max(gaps) < 0.2 and svc.device.names().count("send_gif") >= 1   # loop kept running during the encode


async def test_broken_addon_cannot_block_manual_brightness(svc):
    class Bad:
        name = "bad"
        def on_manual_brightness(self, level):
            raise RuntimeError("nope")
    svc.addons.append(Bad())
    await svc.set_brightness(mode="auto")
    await svc.set_brightness(level=33)
    assert svc.cfg["display"]["brightness"] == 33 and ("brightness", (33,)) in svc.device.calls
    assert "bad" in svc.addon_errors


async def test_emoji_can_be_pinned(svc):
    assert await svc.set_mode({"kind": "emoji", "text": "🦉"})
    assert svc.cfg["pinned"]["kind"] == "emoji"
    assert any(c[0] == "text" and "🦉" in str(c[1]) for c in svc.device.calls)
    with pytest.raises(ValueError):
        await svc.set_mode({"kind": "emoji", "text": ""})


async def test_panel_dropping_mid_addon_tick_is_not_an_addon_error(svc, caplog):
    class Dimmer:
        name = "dimmer"
        async def tick(self, now):
            raise DeviceError("set_brightness failed (RuntimeError: Not connected.)")
    svc.addons.append(Dimmer())
    await svc.tick()
    assert "dimmer" not in svc.addon_errors
    assert not any(r.exc_info for r in caplog.records), "a dropped link shouldn't log a traceback"


async def test_addon_error_clears_once_it_works_again(svc):
    class Flaky:
        name = "flaky"
        fail = True
        async def tick(self, now):
            if self.fail:
                raise RuntimeError("sensor hiccup")
    f = Flaky()
    svc.addons.append(f)
    await svc.tick()
    assert "flaky" in svc.addon_errors
    f.fail = False
    await svc.tick()
    assert "flaky" not in svc.addon_errors


async def test_mode_owl_plays_the_owl_slot_even_with_a_session_up(svc):
    svc.layers["claude"] = Layer("claude", "k1", b"GIF89a")
    assert await svc.set_mode({"kind": "owl"})
    assert svc.device.calls[-1] == ("play_slots", ([OWL_SLOT],))
    assert svc.screen.kind == "pinned"


async def test_idle_timeout_can_be_changed_and_applies_now(svc):
    svc.set_idle(after_min=0)
    assert svc.cfg["display"]["idle_after_min"] == 0 and svc.cfg["display"]["idle"] == "owl"
    svc.set_idle("clock", after_min=2.5)
    assert svc.cfg["display"]["idle_after_min"] == 2.5 and svc.cfg["display"]["idle"] == "clock"
    assert svc.status()["idle_after_min"] == 2.5
    with pytest.raises(ValueError):
        svc.set_idle(after_min=-1)
    with pytest.raises(ValueError):
        svc.set_idle()


async def test_gallery_with_no_files_replays_what_is_on_the_panel(svc, tmp_path):
    files = [png(tmp_path / f"{i}.png", (40 * i, 10, 10)) for i in range(1, 4)]
    await svc.set_mode({"kind": "gallery", "items": files, "every": 30})
    await svc.set_mode({"kind": "owl"})
    n = len(svc.device.calls)
    assert await svc.set_mode({"kind": "gallery"})
    after = svc.device.calls[n:]
    assert ("play_slots", ([1, 2, 3],)) in after
    assert not [c for c in after if c[0] in ("send_gif", "delete_slot")], "replaying must not touch the slots"
    assert {1, 2, 3} <= set(svc.device.slots)


async def test_gallery_with_no_files_and_nothing_saved_explains(svc):
    with pytest.raises(ValueError, match="no gallery"):
        await svc.set_mode({"kind": "gallery", "items": []})


async def test_gallery_add_keeps_the_saved_gallery_even_when_something_else_is_pinned(svc, tmp_path):
    files = [png(tmp_path / f"{i}.png", (40 * i, 10, 10)) for i in range(1, 4)]
    await svc.set_mode({"kind": "gallery", "items": files, "every": 30})
    await svc.set_mode({"kind": "owl"})
    n = len(svc.device.calls)
    await svc.set_mode({"kind": "gallery", "items": [png(tmp_path / "new.png", (9, 9, 200))], "add": True})
    after = svc.device.calls[n:]
    assert not [c for c in after if c[0] == "delete_slot"]
    assert [c[1][1] for c in after if c[0] == "send_gif"] == [4]
    assert ("play_slots", ([1, 2, 3, 4],)) in after


async def test_gallery_add_works_on_a_gallery_saved_by_an_older_pixowl(svc, tmp_path):
    svc.state["gallery_count"] = 7                 # saved by an older pixowl: no file list
    await svc.set_mode({"kind": "gallery", "items": [png(tmp_path / "new.png", (9, 9, 200))], "add": True})
    assert not [c for c in svc.device.calls if c[0] == "delete_slot"]
    assert [c[1][1] for c in svc.device.calls if c[0] == "send_gif"] == [8]
    assert ("play_slots", (list(range(1, 9)),)) in svc.device.calls


async def test_off_stays_off_while_things_happen_in_the_background(svc):
    await svc.tick()                                   # idle owl drawn
    await svc.set_power(False)
    n = len(svc.device.calls)
    svc.set_layer("claude", Layer("claude", "k2", b"GIF89a"))
    svc.last_key = None
    await svc.tick()
    await svc.apply_brightness(60)                    # e.g. macos_light following the room
    assert svc.device.calls[n:] == [], svc.device.calls[n:]
    assert svc.status()["power"] == "off"


async def test_on_redraws_and_a_command_while_off_turns_it_back_on(svc):
    await svc.set_power(False)
    await svc.set_power(True)
    await svc.tick()
    assert ("play_slots", ([OWL_SLOT],)) in svc.device.calls
    await svc.set_power(False)
    await svc.overlay("say", {"text": "hi"}, 5)
    assert ("power", (True,)) in svc.device.calls[-3:]
    assert svc.status()["power"] == "on"


async def test_shutting_down_while_off_leaves_it_dark(svc):
    await svc.set_power(False)
    n = len(svc.device.calls)
    await svc.prepare_exit()
    assert svc.device.calls[n:] == []


async def _three(svc, tmp_path):
    files = [png(tmp_path / f"{n}.png", (60 * i, 10, 10)) for i, n in enumerate(("cat", "dog", "owl"), 1)]
    await svc.set_mode({"kind": "gallery", "items": files, "every": 30})
    return files


async def test_gallery_lists_slots_with_the_original_file_names(svc, tmp_path):
    await _three(svc, tmp_path)
    assert svc.gallery_list() == [{"slot": 1, "name": "cat.png"}, {"slot": 2, "name": "dog.png"},
                                  {"slot": 3, "name": "owl.png"}]


async def test_removing_one_image_leaves_the_others_alone(svc, tmp_path):
    await _three(svc, tmp_path)
    n = len(svc.device.calls)
    await svc.gallery_remove([2])
    assert svc.device.calls[n:] == [("delete_slot", (2,)), ("play_slots", ([1, 3],))]
    assert [i["name"] for i in svc.gallery_list()] == ["cat.png", "owl.png"]


async def test_adding_after_a_remove_fills_the_gap(svc, tmp_path):
    await _three(svc, tmp_path)
    await svc.gallery_remove([2])
    n = len(svc.device.calls)
    await svc.set_mode({"kind": "gallery", "items": [png(tmp_path / "fox.png", (9, 99, 9))], "add": True})
    assert [c[1][1] for c in svc.device.calls[n:] if c[0] == "send_gif"] == [2]
    assert ("play_slots", ([1, 2, 3],)) in svc.device.calls[n:]
    assert svc.gallery_list()[1] == {"slot": 2, "name": "fox.png"}


async def test_removing_while_something_else_shows_does_not_take_over_the_screen(svc, tmp_path):
    await _three(svc, tmp_path)
    await svc.set_mode({"kind": "owl"})
    n = len(svc.device.calls)
    await svc.gallery_remove([1])
    assert svc.device.calls[n:] == [("delete_slot", (1,))]


async def test_removing_the_last_image_unpins_the_gallery(svc, tmp_path):
    f = png(tmp_path / "a.png", (9, 9, 9))
    await svc.set_mode({"kind": "gallery", "items": [f]})
    await svc.gallery_remove([1])
    assert svc.gallery_list() == [] and svc.cfg["pinned"]["kind"] == "auto"


async def test_removing_a_slot_that_is_not_in_the_gallery_explains(svc, tmp_path):
    await _three(svc, tmp_path)
    with pytest.raises(ValueError, match="slot 9"):
        await svc.gallery_remove([9])
    assert not [c for c in svc.device.calls if c[0] == "delete_slot"]


async def test_adding_more_than_fits_is_refused(svc, tmp_path):
    await _three(svc, tmp_path)
    f = png(tmp_path / "x.png", (1, 2, 3))
    with pytest.raises(ValueError, match="room for 26"):
        await svc.set_mode({"kind": "gallery", "items": [f] * 27, "add": True})


async def test_an_add_cut_short_by_a_dropped_panel_resumes_without_duplicates(svc, tmp_path):
    await _three(svc, tmp_path)
    new = [png(tmp_path / f"n{i}.png", (5, 5, 40 * i)) for i in range(1, 4)]
    real_send = svc.device._inner.send_gif          # the inner device: the proxy's lock is already held
    sent = []

    async def flaky(data, slot=0, timeout=0):
        if len(sent) == 1:
            raise DeviceError("dropped")
        sent.append(slot)
        return await real_send(data, slot=slot, timeout=timeout)
    svc.device.send_gif = flaky
    with pytest.raises(DeviceError):
        await svc.set_mode({"kind": "gallery", "items": new, "add": True})
    svc.device.send_gif = real_send
    svc.last_key = None
    await svc.tick()
    assert sorted(svc.device.slots) == [1, 2, 3, 4, 5, 6] + ([30] if 30 in svc.device.slots else [])
    assert [i["name"] for i in svc.gallery_list()][3:] == ["n1.png", "n2.png", "n3.png"]


# ---------------------------------------------------------------- live drawing
async def test_live_session_draws_pixels_and_holds_the_screen(svc):
    await svc.live_start("snake")
    assert svc.device.names()[-2:] == ["send_gif", "live"]          # black frame, then live mode
    await svc.live_pixels("snake", [[1, 2, "ff0000"], [3, 4, "00ff00"]])
    assert svc.device.canvas == {(1, 2): "ff0000", (3, 4): "00ff00"}
    n = len(svc.device.calls)
    svc.set_layer("claude", Layer("claude", "k9", b"GIF89a"))
    svc.last_key = None
    await svc.tick()
    assert svc.device.calls[n:] == [], "background screens wait while a live session runs"
    assert svc.status()["showing"] == "snake (live)"


async def test_live_stop_hands_the_panel_back(svc):
    await svc.live_start("snake")
    await svc.live_stop("snake")
    assert ("live", (False,)) in svc.device.calls
    await svc.tick()
    assert ("play_slots", ([OWL_SLOT],)) in svc.device.calls[-2:]


async def test_only_the_owner_can_draw(svc):
    await svc.live_start("snake")
    with pytest.raises(ValueError, match="snake"):
        await svc.live_start("tetris")
    with pytest.raises(ValueError, match="snake"):
        await svc.live_pixels("tetris", [[0, 0, "ffffff"]])


async def test_a_silent_live_session_expires(svc):
    await svc.live_start("snake")
    svc.clock.t += 11
    await svc.tick()
    assert svc.live_owner is None and ("live", (False,)) in svc.device.calls


async def test_live_wakes_leds_that_were_off(svc):
    await svc.set_power(False)
    await svc.live_start("snake")
    assert svc.status()["power"] == "on"


async def test_bad_pixels_are_refused_before_anything_is_sent(svc):
    await svc.live_start("snake")
    n = len(svc.device.calls)
    with pytest.raises(ValueError):
        await svc.live_pixels("snake", [[0, 0, "ffffff"], [40, 0, "ffffff"]])
    assert svc.device.calls[n:] == []


async def test_message_overlay_sends_our_own_fitted_gif(svc):
    await svc.overlay("message", {"text": "OPEN", "color": "28e678", "style": "fit"}, 5)
    assert svc.device.names()[-1] == "send_gif"
    from pixowl.render import message
    assert svc.device.last_gif == message.message_gif("OPEN", "28e678", "fit")


async def test_message_can_be_pinned_and_bad_text_is_refused(svc):
    assert await svc.set_mode({"kind": "message", "text": "HALF OFF RUGS", "color": "ffc800"})
    assert svc.device.names()[-1] == "send_gif"
    with pytest.raises(ValueError):
        await svc.set_mode({"kind": "message", "text": "x" * 41})
    with pytest.raises(ValueError):
        await svc.overlay("message", {"text": "hi", "color": "nope"}, 5)


# ---------------------------------------------------------------- the web app's library
def _strip(colours):
    import io
    im = Image.new("RGB", (32 * len(colours), 32))
    for i, c in enumerate(colours):
        im.paste(c, (i * 32, 0, i * 32 + 32, 32))
    b = io.BytesIO(); im.save(b, "PNG")
    return b.getvalue()


def _pic(svc, colour):
    return svc.library.add_picture("p", _strip([colour]), [1000])["id"]


async def test_showing_saved_things_returns_at_once_and_the_tick_puts_them_up(svc):
    a, b = _pic(svc, (200, 0, 0)), _pic(svc, (0, 200, 0))
    await svc.show_library([a, b, "b-owl"])
    assert "send_gif" not in svc.device.names()                     # nothing sent by the request
    assert svc.cfg["pinned"] == {"kind": "library", "items": [a, b, "b-owl"]}
    await svc.tick()
    slots = svc.device.playing
    assert len(slots) == 3 and slots[-1] == OWL_SLOT
    assert {svc.gallery.lib(s) for s in slots[:2]} == {a, b}
    assert svc.library_view()["showing"] == [a, b, "b-owl"]


async def test_showing_the_same_things_again_uploads_nothing(svc):
    a, b = _pic(svc, (200, 0, 0)), _pic(svc, (0, 200, 0))
    await svc.show_library([a, b]); await svc.tick()
    n = len(svc.device.calls)
    await svc.show_library(["b-owl"]); await svc.tick()
    await svc.show_library([b, a]); await svc.tick()
    assert [c for c in svc.device.calls[n:] if c[0] == "send_gif" and c[1][1] != OWL_SLOT] == []
    await svc.show_library([a]); await svc.tick()                 # alone, and already on the panel: just play it
    assert svc.device.names()[-1] == "play_slots" and svc.gallery.lib(svc.device.playing[0]) == a


async def test_one_new_thing_is_sent_as_a_single_loop_like_the_cli(svc):
    a = _pic(svc, (200, 0, 0))
    await svc.show_library(["b-fire"]); await svc.tick()
    assert ("send_gif", (len(svc.library.preview("b-fire")), 0)) in svc.device.calls
    assert svc.device.last_gif == svc.library.preview("b-fire")
    assert not svc.gallery.slots()                                # nothing saved into a slot


async def test_showing_now_waits_until_the_panel_has_it(svc):
    a, b = _pic(svc, (200, 0, 0)), _pic(svc, (0, 200, 0))
    await svc.show_library([a, b])
    v = svc.library_view()
    assert v["showing"] == [] and v["pending"]["items"] == [a, b]
    await svc.tick()
    v = svc.library_view()
    assert v["showing"] == [a, b] and v["pending"] is None


async def test_an_unreachable_panel_leaves_the_pick_pending(svc):
    svc.device._inner.fail_connect = True
    await svc.show_library(["b-owl"]); await svc.tick()
    assert svc.library_view()["pending"]["items"] == ["b-owl"]


async def test_a_cycle_upload_reports_time_left(svc, monkeypatch):
    a, b = _pic(svc, (200, 0, 0)), _pic(svc, (0, 200, 0))
    seen = []
    real = svc.device._inner.send_gif

    async def spy(data, slot=0, timeout=30):
        seen.append(dict(svc.sending))
        await real(data, slot, timeout)
    monkeypatch.setattr(svc.device._inner, "send_gif", spy)
    await svc.show_library([a, b]); await svc.tick()
    assert [s["done"] for s in seen] == [0, 1] and all(s["total"] == 2 for s in seen)
    assert seen[0]["eta_s"] >= seen[1]["eta_s"] >= 0


async def test_a_full_panel_makes_room_by_replacing_slots_not_in_the_pick(svc):
    ids = [_pic(svc, (i, 0, 0)) for i in range(1, 31)]
    await svc.show_library(ids[:29]); await svc.tick()
    assert len(svc.gallery.slots()) == 29
    await svc.show_library([ids[29], ids[0]]); await svc.tick()
    assert len(svc.device.playing) == 2
    assert [svc.gallery.lib(s) for s in svc.device.playing] == [ids[29], ids[0]]


async def test_the_clock_shows_on_its_own(svc):
    await svc.show_library(["b-clock"]); await svc.tick()
    assert svc.device.names()[-1] == "clock"
    with pytest.raises(ValueError, match="own"):
        await svc.show_library(["b-clock", "b-owl"])


async def test_bad_picks_are_refused(svc):
    for bad in ([], ["nope"], "b-owl"):
        with pytest.raises(ValueError):
            await svc.show_library(bad)


async def test_deleting_a_showing_item_takes_it_out_of_the_cycle(svc):
    a, b = _pic(svc, (200, 0, 0)), _pic(svc, (0, 200, 0))
    await svc.show_library([a, b]); await svc.tick()
    await svc.library_delete(a)
    assert svc.cfg["pinned"] == {"kind": "library", "items": [b]}
    assert a not in {svc.gallery.lib(s) for s in svc.gallery.slots()}
    await svc.tick()
    assert [svc.gallery.lib(s) for s in svc.device.playing] == [b]
    await svc.library_delete(b)
    assert svc.cfg["pinned"] == {"kind": "auto"}


async def test_a_scrolling_message_is_not_slowed_down_to_fill_its_turn(svc):
    import io
    m = svc.library.add_message("lunch is here, come and get it", "ffffff", "scroll")["id"]
    await svc.show_library([m, "b-owl"]); await svc.tick()
    with Image.open(io.BytesIO(svc.device.slots[svc.device.playing[0]])) as im:
        durs = []
        for i in range(im.n_frames):
            im.seek(i); durs.append(im.info["duration"])
    assert max(durs) <= 130


async def test_library_view_reports_what_is_showing_when_not_picked_from_the_library(svc):
    await svc.tick()                                   # idle owl
    assert svc.library_view()["showing"] == ["b-owl"]
    await svc.set_mode({"kind": "effect", "name": "fire"})
    assert svc.library_view()["showing"] == ["b-fire"]


async def test_status_describes_saved_picks_in_words(svc):
    a = _pic(svc, (200, 0, 0))
    await svc.show_library([a, "b-owl"]); await svc.tick()
    assert svc.status()["showing"] == "2 saved things taking turns (pinned)"
    await svc.show_library(["b-owl"]); await svc.tick()
    assert svc.status()["showing"] == "Owl (pinned)"


# ---- a link that drops on its own: pixowl doesn't guess what the panel did meanwhile
async def _drop(svc):
    await svc.tick()                       # first connect + first draw
    svc.device.calls.clear()
    svc.device.connected = False           # unplugged, out of range, Mac asleep: we can't tell which
    await svc.tick()


async def test_a_dropped_link_is_reported_and_nothing_is_resent(svc):
    await _drop(svc)
    for _ in range(5):
        await svc.tick()
    assert svc.device.calls == [], "no reconnect just to re-send what was showing"
    st = svc.status()
    assert not st["connected"] and st["link_dropped_at"]
    assert st["showing"] is None and st["power"] == "unknown"


async def test_a_dropped_link_forgets_off(svc):
    await svc.tick()
    await svc.set_power(False)
    svc.device.calls.clear()
    svc.device.connected = False
    await svc.tick()
    assert not svc.leds_off, "unplugging turns the panel back on, so off can't be assumed"
    assert svc.device.calls == []


async def test_a_command_after_a_drop_reconnects_and_sends_only_that(svc):
    await _drop(svc)
    await svc.overlay("say", {"text": "hi"}, 5)
    await svc.tick()
    assert "brightness" not in svc.device.names() and "power" not in svc.device.names()
    assert "text" in svc.device.names()
    st = svc.status()
    assert st["connected"] and st["link_dropped_at"] is None and st["power"] == "on"


async def test_a_new_screen_after_a_drop_is_still_drawn(svc):
    # Something new (a Claude session changing state, a command) isn't a guess: it's drawn.
    await _drop(svc)
    svc.set_layer("x", Layer(name="x", key="new", gif=b"GIF89a-new", priority=50))
    await svc.tick()
    assert "send_gif" in svc.device.names() and "brightness" not in svc.device.names()


async def test_pausing_is_not_a_drop(svc):
    await svc.tick()
    await svc.pause()
    await svc.tick()
    assert svc.status()["link_dropped_at"] is None


# ---- `pixowl status` asks the panel whether the link is really up
async def test_checking_the_link_confirms_a_live_one(svc):
    await svc.tick()
    assert await svc.check_link() is True
    assert "ping" in svc.device.names() and svc.status()["link_checked_at"]


async def test_checking_the_link_finds_a_dead_one(svc):
    await svc.tick()
    svc.device.ping_fails = True
    assert await svc.check_link() is False
    st = svc.status()
    assert not st["connected"] and st["link_dropped_at"] and st["showing"] is None


async def test_checking_the_link_never_connects(svc):
    # Not connected means there's nothing to check; connecting would flash the Bluetooth logo.
    assert await svc.check_link() is False
    assert svc.device.calls == [] and not svc.device.connected


async def test_checking_the_link_while_sending_does_not_wait(svc):
    await svc.tick()
    async with svc._draw:                  # an upload is in progress: that itself shows the link is up
        assert await asyncio.wait_for(svc.check_link(), 0.5) is True
    assert "ping" not in svc.device.names()
