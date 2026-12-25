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
    # each still is saved as a 10 s hold and listed three times for its 30 s turn; the owl once
    assert slots == [slots[0]] * 3 + [slots[3]] * 3 + [OWL_SLOT]
    assert [svc.gallery.lib(slots[0]), svc.gallery.lib(slots[3])] == [a, b]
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
    assert [svc.gallery.lib(s) for s in dict.fromkeys(svc.device.playing)] == [ids[29], ids[0]]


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


async def test_a_dropped_link_is_reported_while_the_panel_is_away(svc):
    await svc.tick()
    svc.device.calls.clear()
    svc.device._inner.fail_connect = True
    svc.device.connected = False
    for _ in range(5):
        await svc.tick()
    assert svc.device.calls == []
    st = svc.status()
    assert not st["connected"] and st["link_dropped_at"]
    assert st["showing"] is None and st["power"] == "unknown"


async def test_when_the_panel_comes_back_the_current_screen_is_redrawn(svc):
    # A replugged panel plays every saved slot (DEVICE_NOTES "Power-up"): don't leave it like that.
    a, b = _pic(svc, (200, 0, 0)), _pic(svc, (0, 200, 0))
    await svc.show_library([a, b]); await svc.tick()
    svc.device.calls.clear()
    svc.device._inner.fail_connect = True
    svc.device.connected = False
    await svc.tick()
    assert svc.device.calls == []
    svc.device._inner.fail_connect = False
    svc.clock.t += 5                                           # past the reconnect backoff
    await svc.tick()
    assert svc.device.names() == ["play_slots"], "slots are still there: one playlist command, no uploads"
    st = svc.status()
    assert st["connected"] and st["link_dropped_at"] is None and "brightness" not in svc.device.names()


async def test_a_dropped_link_forgets_off(svc):
    await svc.tick()
    await svc.set_power(False)
    svc.device.calls.clear()
    svc.device._inner.fail_connect = True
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


async def test_attention_layer_interrupts_pinned_then_restores_the_pick(svc):
    await svc.set_mode({"kind": "library", "items": [_pic(svc, (90, 9, 9)), _pic(svc, (9, 90, 9))]})
    plays = svc.device.names().count("play_slots")
    svc.set_layer("claude", Layer("claude", "k1", b"GIF89a-attn", attention=True))
    await svc.tick()
    assert svc.device.last_gif == b"GIF89a-attn"
    svc.set_layer("claude", None)
    await svc.tick()
    assert svc.device.names().count("play_slots") == plays + 1


async def test_commands_and_tick_never_overlap_on_the_device(tmp_home):
    cfg = config.load_config()
    cfg["device"]["address"] = "00000000-0000-0000-0000-000000000000"
    dev = SlowDevice()
    svc = Service(cfg, {}, dev, clock=Clock())
    ids = [_pic(svc, (40 * i, 10, 10)) for i in range(1, 4)]

    async def ticker():
        for _ in range(40):
            await svc.tick()
            await asyncio.sleep(0.01)

    await asyncio.gather(svc.set_mode({"kind": "library", "items": ids}), ticker(),
                         svc.overlay("say", {"text": "hi"}, 5))
    assert dev.max_inflight == 1
    uploads = [c for c in dev.calls if c[0] == "send_gif" and c[1][1] in (1, 2, 3)]
    assert sorted(u[1][1] for u in uploads) == [1, 2, 3]          # each slot exactly once
    assert dev.names().count("text") == 1


async def test_a_broken_saved_file_does_not_wedge_the_loop(svc):
    """A saved picture that fails to decode is reported once, not retried 4x a second forever."""
    a, b = _pic(svc, (9, 9, 90)), _pic(svc, (90, 9, 9))
    (svc.library.root / "items" / f"{a}.gif").write_bytes(b"GIF89a" + b"\x00" * 40)
    svc.cfg["pinned"] = {"kind": "library", "items": [a, b]}
    await svc.tick()
    n = len(svc.device.calls)
    await svc.tick(); await svc.tick()
    assert len(svc.device.calls) == n
    assert any(w.startswith("couldn't show") for w in svc.status()["warnings"])


async def test_encoding_a_pick_does_not_block_the_event_loop(svc, monkeypatch):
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
    ids = [_pic(svc, (9, 9, 200)), _pic(svc, (200, 9, 9))]
    hb = asyncio.create_task(heartbeat())
    await asyncio.sleep(0.05)
    await svc.set_mode({"kind": "library", "items": ids})
    await hb
    gaps = [b - a for a, b in zip(beats, beats[1:])]
    assert max(gaps) < 0.2 and svc.device.names().count("send_gif") >= 1   # loop kept running during the encode


async def test_pinning_a_clock_face_makes_it_the_default_everywhere(svc):
    await svc.set_mode({"kind": "clock", "style": 8})
    assert svc.cfg["display"]["clock_style"] == 8 and svc.cfg["pinned"] == {"kind": "clock"}
    assert svc.device.calls[-1][0] == "clock" and svc.device.calls[-1][1][0] == 8


async def test_a_saved_thing_can_show_for_a_few_seconds(svc):
    a = _pic(svc, (9, 200, 9))
    await svc.overlay("item", {"id": a}, 5)
    assert svc.device.last_gif == svc.library.preview(a)
    with pytest.raises(ValueError):
        await svc.overlay("item", {"id": "nope"}, 5)


async def test_the_web_app_sees_the_brightness(svc):
    await svc.set_brightness(level=42)
    v = svc.library_view()
    assert v["brightness"] == 42 and v["brightness_mode"] == "manual"



async def test_picture_clock_uses_a_saved_picture(svc):
    import base64, io
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (32, 32), (255, 255, 255)).save(b, "PNG")
    item = svc.library.add_picture("dog", b.getvalue(), [1000])
    await svc.set_mode({"kind": "clock", "style": "picture", "picture": item["id"]})
    assert svc.cfg["display"]["clock_style"] == "picture" and svc.cfg["display"]["clock_picture"] == item["id"]
    assert "send_gif" in svc.device.names() and "clock" not in svc.device.names()
    assert svc.library.clock_picture == item["id"]


async def test_picture_clock_needs_a_picture(svc):
    with pytest.raises(ValueError):
        await svc.set_mode({"kind": "clock", "style": "picture"})
    with pytest.raises(ValueError):
        await svc.set_mode({"kind": "clock", "style": "picture", "picture": "b-fire"})


def test_unknown_clock_face_is_refused(svc):
    with pytest.raises(ValueError):
        svc.set_clock_style("nope")


async def test_picture_clock_keeps_its_picture_after_the_saved_one_is_deleted(svc):
    import io
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (32, 32), (255, 255, 255)).save(b, "PNG")
    item = svc.library.add_picture("dog", b.getvalue(), [1000])
    await svc.set_mode({"kind": "clock", "style": "picture", "picture": item["id"]})
    before = svc.library.preview("b-clock")
    svc.library.delete(item["id"])
    assert svc.library.clock_image() is not None
    assert svc.library.preview("b-clock") == before
    await svc.custom_clock()
    assert svc.cfg["display"]["clock_style"] == "picture"


# ---- gallery.keep_on_panel = false: only the owl lives on the panel, so that's all a power cut shows
@pytest.fixture
def owl_only(svc):
    svc.cfg["gallery"]["keep_on_panel"] = False
    return svc


async def test_owl_only_clears_every_other_slot_once_with_the_owl_showing(owl_only):
    svc = owl_only
    svc.device._inner.slots = {1: b"old", 7: b"from another computer", 25: b"old"}
    svc.gallery.put(1, "h", "old", 3)
    await svc.tick()
    calls = svc.device.calls
    assert sorted(c[1][0] for c in calls if c[0] == "delete_slot") == list(range(1, 30))
    first = calls.index(("delete_slot", (1,)))
    assert ("play_slots", ([OWL_SLOT],)) in calls[:first], "nothing being deleted is on screen"
    assert list(svc.device._inner.slots) == [OWL_SLOT] and svc.gallery.slots() == []
    svc.last_key = None
    await svc.tick()
    assert svc.device.names().count("delete_slot") == 29, "once is enough"


async def test_owl_only_takes_turns_without_saving_anything(owl_only):
    svc = owl_only
    a, b = _pic(svc, (200, 0, 0)), _pic(svc, (0, 200, 0))
    await svc.show_library([a, b, "b-owl"]); await svc.tick()
    assert svc.device.last_gif == svc.library.preview(a)
    assert svc.library_view()["showing"] == [a, b, "b-owl"]
    n = len(svc.device.calls)
    svc.clock.t += 20; await svc.tick()
    assert svc.device.calls[n:] == [], "still the first one's turn"
    svc.clock.t += 11; await svc.tick()
    assert svc.device.last_gif == svc.library.preview(b)
    svc.clock.t += 30; await svc.tick()
    assert svc.device.calls[-1] == ("play_slots", ([OWL_SLOT],))
    svc.clock.t += 30; await svc.tick()
    assert svc.device.last_gif == svc.library.preview(a), "and round again"
    assert list(svc.device._inner.slots) == [OWL_SLOT] and svc.gallery.slots() == []


async def test_owl_only_starts_a_new_pick_from_its_first_thing(owl_only):
    svc = owl_only
    a, b, c = _pic(svc, (200, 0, 0)), _pic(svc, (0, 200, 0)), _pic(svc, (0, 0, 200))
    await svc.show_library([a, b]); await svc.tick()
    svc.clock.t += 45; await svc.tick()
    await svc.show_library([c, a]); await svc.tick()
    assert svc.device.last_gif == svc.library.preview(c)
    svc.clock.t += 29; await svc.tick()
    assert svc.device.last_gif == svc.library.preview(c), "with a full turn"


async def test_owl_only_carries_on_when_something_taking_turns_is_deleted(owl_only):
    svc = owl_only
    a, b, c = _pic(svc, (200, 0, 0)), _pic(svc, (0, 200, 0)), _pic(svc, (0, 0, 200))
    await svc.show_library([a, b, c]); await svc.tick()
    await svc.library_delete(a); await svc.tick()
    assert svc.device.last_gif == svc.library.preview(b)
    assert svc.library_view()["showing"] == [b, c]


async def test_owl_only_finishes_clearing_after_the_link_drops_halfway(owl_only, monkeypatch):
    svc = owl_only
    inner, real, n = svc.device._inner, svc.device._inner.delete_slot, []

    async def flaky(slot):
        n.append(slot)
        if len(n) == 5:
            inner.connected = False
            raise DeviceError("gone")
        await real(slot)
    monkeypatch.setattr(inner, "delete_slot", flaky)
    await svc.tick()
    assert not svc.state.get("panel_cleared")
    svc.clock.t += 5
    await svc.tick()
    assert svc.state.get("panel_cleared") and set(n) == set(range(1, 30))
