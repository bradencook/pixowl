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


async def test_show_rejects_non_image_400(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    r = await c.post("/v1/overlay", json={"op": "show", "image_b64": base64.b64encode(b"nope").decode(),
                                          "filename": "x.gif"})
    assert r.status == 400 and "image" in (await r.json())["error"]


async def test_show_b64_ok(aiohttp_client, svc, tmp_path):
    p = tmp_path / "a.png"; Image.new("RGB", (8, 8), (200, 0, 0)).save(p)
    c = await aiohttp_client(api.create_app(svc))
    r = await c.post("/v1/overlay", json={"op": "show", "image_b64": base64.b64encode(p.read_bytes()).decode(),
                                          "filename": "a.png"})
    assert r.status == 200 and "send_gif" in svc.device.names()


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


async def test_token_required_when_set(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc, token="s3cret"))
    assert (await c.get("/v1/status")).status == 401
    r = await c.get("/v1/status", headers={"Authorization": "Bearer s3cret"})
    assert r.status == 200


async def test_serve_refuses_lan_without_token(svc):
    with pytest.raises(ValueError):
        await api.serve(svc, "0.0.0.0", 7695, "")


async def test_path_upload_refused_from_non_loopback(aiohttp_client, svc, monkeypatch, tmp_path):
    p = tmp_path / "a.png"; Image.new("RGB", (8, 8)).save(p)
    monkeypatch.setattr(api, "_is_loopback", lambda request: False)
    c = await aiohttp_client(api.create_app(svc))
    r = await c.post("/v1/overlay", json={"op": "show", "path": str(p)})
    assert r.status == 400


async def test_mode_and_idle_and_layers(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc))
    assert (await c.put("/v1/mode", json={"kind": "clock"})).status == 200
    assert (await c.put("/v1/idle", json={"kind": "gallery"})).status == 200
    assert (await c.put("/v1/idle", json={"kind": "nope"})).status == 400
    r = await c.post("/v1/layers/ext", json={"gif_b64": base64.b64encode(b"GIF89a").decode(), "attention": True})
    assert r.status == 200 and svc.layers["ext"].attention
    assert (await c.delete("/v1/layers/ext")).status == 200 and "ext" not in svc.layers


def _truncated_png(tmp_path):
    p = tmp_path / "full.png"
    Image.effect_noise((64, 64), 80).convert("RGB").save(p)
    data = p.read_bytes()
    return data[: len(data) // 2]


async def test_show_rejects_truncated_image_400_before_device(aiohttp_client, svc, tmp_path):
    c = await aiohttp_client(api.create_app(svc))
    r = await c.post("/v1/overlay", json={"op": "show", "filename": "half.png",
                                          "image_b64": base64.b64encode(_truncated_png(tmp_path)).decode()})
    assert r.status == 400 and "image" in (await r.json())["error"]
    assert svc.device.calls == []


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


async def test_gallery_list_and_remove_routes(aiohttp_client, svc, tmp_path):
    files = []
    for i, n in enumerate(("cat", "dog"), 1):
        Image.new("RGB", (32, 32), (90 * i, 9, 9)).save(tmp_path / f"{n}.png")
        files.append(str(tmp_path / f"{n}.png"))
    c = await aiohttp_client(api.create_app(svc))
    assert (await c.put("/v1/mode", json={"kind": "gallery", "items": files})).status == 200
    r = await c.get("/v1/gallery")
    assert (await r.json())["items"] == [{"slot": 1, "name": "cat.png"}, {"slot": 2, "name": "dog.png"}]
    assert (await c.post("/v1/gallery/remove", json={"slots": [1]})).status == 200
    assert (await (await c.get("/v1/gallery")).json())["items"] == [{"slot": 2, "name": "dog.png"}]
    assert (await c.post("/v1/gallery/remove", json={"slots": [7]})).status == 400
    assert (await c.post("/v1/gallery/remove", json={"slots": "1"})).status == 400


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


async def test_web_app_page_is_served_without_a_token(aiohttp_client, svc):
    c = await aiohttp_client(api.create_app(svc, token="s3cret"))
    r = await c.get("/")
    assert r.status == 200 and "text/html" in r.headers["Content-Type"]
    r = await c.get("/app/app.js")
    assert r.status == 200 and "javascript" in r.headers["Content-Type"]
    assert (await c.get("/v1/library")).status == 401          # the data still needs the token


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
