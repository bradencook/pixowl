import base64

import pytest
from PIL import Image

from pixowl import api, config
from pixowl.device import FakeDevice
from pixowl.service import Service


@pytest.fixture
def svc(tmp_home):
    cfg = config.load_config()
    cfg["device"]["address"] = "00000000-0000-0000-0000-000000000000"
    return Service(cfg, {}, FakeDevice())


async def test_status_ok(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    r = await c.get("/v1/status")
    assert r.status == 200 and (await r.json())["paused"] is False


async def test_overlay_say(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    r = await c.post("/v1/overlay", json={"op": "say", "text": "hi", "secs": 3})
    assert r.status == 200
    assert svc.device.calls[-1][0] == "text"


async def test_paused_returns_409(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    await c.post("/v1/service/pause")
    r = await c.post("/v1/overlay", json={"op": "say", "text": "hi"})
    assert r.status == 409 and (await r.json())["error"] == "paused"


async def test_unreachable_returns_503(aiohttp_client, svc):
    svc.device.fail_connect = True
    c = await aiohttp_client(api.create_app(svc))
    r = await c.post("/v1/overlay", json={"op": "say", "text": "hi"})
    assert r.status == 503 and (await r.json())["error"] == "panel not reachable"


async def test_there_is_no_key_and_an_old_one_is_ignored(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    assert (await c.get("/v1/status")).status == 200
    assert (await c.get("/v1/status", headers={"Authorization": "Bearer old-key"})).status == 200


async def test_only_this_computer_unless_opened_to_the_network(aiohttp_client, svc):
    local = await aiohttp_client(api.create_app(svc))
    assert (await local.get("/v1/status", headers={"Host": "pixowl.local"})).status == 403
    lan = await aiohttp_client(api.create_app(svc, local_only=False))
    assert (await lan.get("/v1/status", headers={"Host": "pixowl.local"})).status == 200
    r = await lan.put("/v1/idle", json={"kind": "owl"}, headers={"Host": "pixowl.local", "Origin": "http://evil.example"})
    assert r.status == 403                                     # another web site still can't drive it


def test_an_old_config_key_is_dropped(tmp_home):
    from pixowl import paths
    paths.config_path().parent.mkdir(parents=True, exist_ok=True)
    paths.config_path().write_text('[api]\nhost = "0.0.0.0"\ntoken = "old"\n')
    cfg = config.load_config()
    assert cfg["api"] == {"host": "0.0.0.0", "port": 7695}


async def test_mode_and_idle_and_layers(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    assert (await c.put("/v1/mode", json={"kind": "clock"})).status == 200
    assert (await c.put("/v1/idle", json={"kind": "clock"})).status == 200
    assert (await c.put("/v1/idle", json={"kind": "nope"})).status == 400
    r = await c.post("/v1/layers/ext", json={"gif_b64": base64.b64encode(b"GIF89a").decode(), "attention": True})
    assert r.status == 200 and svc.layers["ext"].attention
    assert (await c.delete("/v1/layers/ext")).status == 200 and "ext" not in svc.layers


async def test_unexpected_error_is_json_500(aiohttp_client, svc, monkeypatch):
    def boom():
        raise RuntimeError("kaput")
    monkeypatch.setattr(svc, "status", boom)
    c = await aiohttp_client(api.create_app(svc))
    r = await c.get("/v1/status")
    assert r.status == 500 and "error" in await r.json()


async def test_cross_site_browser_request_is_refused(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    r = await c.post("/v1/overlay", json={"op": "say", "text": "pwned"}, headers={"Origin": "https://evil.example"})
    assert r.status == 403 and svc.device.calls == []


async def test_non_json_body_is_refused(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    r = await c.post("/v1/overlay", data='{"op": "say", "text": "pwned"}', headers={"Content-Type": "text/plain"})
    assert r.status == 415 and svc.device.calls == []


async def test_dns_rebinding_host_is_refused(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    r = await c.get("/v1/status", headers={"Host": "evil.example:7695"})
    assert r.status == 403


async def test_same_origin_page_is_allowed(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    origin = f"http://{c.host}:{c.port}"
    r = await c.post("/v1/overlay", json={"op": "say", "text": "hi"}, headers={"Origin": origin})
    assert r.status == 200


async def test_idle_route_takes_a_timeout(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    assert (await c.put("/v1/idle", json={"after_min": 3})).status == 200
    assert svc.cfg["display"]["idle_after_min"] == 3
    assert (await c.put("/v1/idle", json={"after_min": "soon"})).status == 400


async def test_live_routes(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    assert (await c.post("/v1/live", json={"owner": "snake"})).status == 200
    assert (await c.post("/v1/live/pixels", json={"owner": "snake", "pixels": [[1, 1, "ff0000"]]})).status == 200
    assert svc.device.canvas == {(1, 1): "ff0000"}
    assert (await c.post("/v1/live/pixels", json={"owner": "other", "pixels": []})).status == 409
    assert (await c.post("/v1/live/pixels", json={"owner": "snake", "pixels": "x"})).status == 400
    assert (await c.post("/v1/live/stop", json={"owner": "snake"})).status == 200
    assert svc.live_owner is None


# ---------------------------------------------------------------- web app
def _strip_b64(n=1):
    import io
    im = Image.new("RGB", (32 * n, 32), (200, 40, 0))
    b = io.BytesIO(); im.save(b, "PNG")
    return base64.b64encode(b.getvalue()).decode()


async def test_web_app_page_is_served(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    r = await c.get("/")
    assert r.status == 200 and "text/html" in r.headers["Content-Type"]
    r = await c.get("/app/app.js")
    assert r.status == 200 and "javascript" in r.headers["Content-Type"]


async def test_library_add_list_preview_delete(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    r = await c.post("/v1/library/pictures", json={"name": "Biscuit", "strip_png_b64": _strip_b64(2),
                                                   "delays": [100, 100]})
    assert r.status == 200
    item = (await r.json())["item"]
    lib = await (await c.get("/v1/library")).json()
    assert lib["items"][0]["id"] == item["id"] and "sending" in lib
    r = await c.get(f"/v1/library/{item['id']}/preview")
    assert r.status == 200 and r.headers["Content-Type"] == "image/gif" and (await r.read())[:3] == b"GIF"
    assert (await c.get("/v1/library/b-fire/preview")).status == 200
    assert (await c.get("/v1/library/nope/preview")).status == 404
    assert (await c.delete(f"/v1/library/{item['id']}")).status == 200
    assert (await c.delete("/v1/library/b-owl")).status == 400


async def test_library_rejects_bad_pictures(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    r = await c.post("/v1/library/pictures", json={"name": "x", "strip_png_b64": "!!", "delays": [100]})
    assert r.status == 400
    r = await c.post("/v1/library/pictures", json={"name": "x", "strip_png_b64": _strip_b64(2), "delays": [100]})
    assert r.status == 400 and "delays" in (await r.json())["error"]


async def test_messages_preview_exactly_and_save(aiohttp_client, svc):
    from pixowl.render import message
    c = await aiohttp_client(api.create_app(svc))
    r = await c.post("/v1/message-preview", json={"text": "OPEN", "color": "28e678", "style": "fit"})
    assert r.status == 200 and r.headers["Content-Type"] == "image/gif"
    assert r.headers["X-Pixowl-Style"] == "fit"
    assert await r.read() == message.message_gif("OPEN", "28e678", "fit")
    r = await c.post("/v1/message-preview", json={"text": "EXTRAORDINARILY", "color": "ffffff", "style": "fit"})
    assert r.headers["X-Pixowl-Style"] == "scroll"
    assert (await c.post("/v1/message-preview", json={"text": ""})).status == 400
    r = await c.post("/v1/library/messages", json={"text": "OPEN", "color": "28e678", "style": "fit"})
    assert r.status == 200 and (await r.json())["item"]["kind"] == "message"


async def test_showing_picks_saved_things(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    r = await c.put("/v1/showing", json={"items": ["b-owl", "b-fire"]})
    assert r.status == 200 and svc.cfg["pinned"] == {"kind": "library", "items": ["b-owl", "b-fire"]}
    assert (await c.put("/v1/showing", json={"items": ["b-clock", "b-owl"]})).status == 400


async def test_status_check_pings_the_panel(aiohttp_client, svc):
    await svc.tick()
    c = await aiohttp_client(api.create_app(svc))
    r = await c.get("/v1/status?check=1")
    assert (await r.json())["link_checked_at"] and "ping" in svc.device.names()
    svc.device.calls.clear()
    await c.get("/v1/status")
    assert "ping" not in svc.device.names()


async def test_a_saved_thing_shows_for_a_few_seconds(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    r = await c.post("/v1/overlay", json={"op": "item", "id": "b-fire", "secs": 5})
    assert r.status == 200 and "send_gif" in svc.device.names()
    r = await c.post("/v1/overlay", json={"op": "item", "id": "nope"})
    assert r.status == 400


async def test_file_paths_and_the_panel_gallery_are_gone_from_the_api(aiohttp_client, svc, tmp_path):
    c = await aiohttp_client(api.create_app(svc))
    assert (await c.post("/v1/overlay", json={"op": "show", "path": str(tmp_path)})).status == 400
    assert (await c.put("/v1/mode", json={"kind": "gallery"})).status == 400
    assert (await c.put("/v1/mode", json={"kind": "playlist"})).status == 400
    assert (await c.get("/v1/gallery")).status == 404


async def test_clock_preview_is_never_cached_by_the_browser(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    r = await c.get("/v1/library/b-clock/preview")
    assert r.status == 200 and r.headers["Cache-Control"] == "no-store"
