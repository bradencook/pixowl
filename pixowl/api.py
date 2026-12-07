"""Local HTTP JSON API (docs/api.md). Bound to 127.0.0.1 unless a token is configured.
Token auth for LAN use follows ipixel-bridge's approach (credited in CREDITS.md)."""
from __future__ import annotations

import base64
import binascii
import hmac
import ipaddress
import time
from pathlib import Path

import logging

from aiohttp import web
from PIL import Image

from pixowl import paths
from pixowl.device import DeviceError
from pixowl.render.gif import InvalidImage
from pixowl.screen import Layer
from pixowl.service import Service, PanelBusy, ServicePaused

MAX_UPLOAD = 20 * 1024 * 1024
log = logging.getLogger("pixowl.api")


class BadRequest(Exception):
    pass


def _is_loopback(request: web.Request) -> bool:
    try:
        return ipaddress.ip_address(request.remote or "").is_loopback
    except ValueError:
        return False


def _err(status: int, msg: str) -> web.Response:
    return web.json_response({"error": msg}, status=status)


@web.middleware
async def _errors(request, handler):
    try:
        return await handler(request)
    except web.HTTPException:
        raise
    except ServicePaused:
        return _err(409, "paused")
    except PanelBusy as e:
        return _err(409, str(e))
    except DeviceError:
        return _err(503, "panel not reachable")
    except (BadRequest, InvalidImage, ValueError, KeyError, TypeError) as e:
        return _err(400, str(e).strip("'\"") or type(e).__name__)
    except (OSError, Image.DecompressionBombError) as e:
        return _err(400, f"couldn't read the image: {e}")
    except Exception:
        log.exception("unexpected error in %s %s", request.method, request.path)
        return _err(500, "internal error; see `pixowl service logs`")


def _is_loopback_name(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def _browser_guard(token: str):
    """Stop web pages from driving the panel through the user's browser.
    - Host must be a loopback name unless a token is set (defeats DNS rebinding).
    - A browser's Origin must be this service itself (cross-site requests get 403).
    - Bodies must be application/json, which browsers can't send cross-site without a preflight."""
    @web.middleware
    async def mw(request, handler):
        if not token and not _is_loopback_name(request.url.host or ""):
            return _err(403, "requests must use 127.0.0.1 or localhost")
        origin = request.headers.get("Origin")
        if origin is not None and origin != f"{request.scheme}://{request.host}":
            return _err(403, "cross-site requests are not allowed")
        if request.can_read_body and request.content_type != "application/json":
            return _err(415, "send the body as application/json")
        return await handler(request)
    return mw


def _auth(token: str):
    @web.middleware
    async def mw(request, handler):
        if token:
            got = request.headers.get("Authorization", "")
            if not hmac.compare_digest(got, f"Bearer {token}"):
                return _err(401, "missing or wrong token")
        return await handler(request)
    return mw


async def _body(request) -> dict:
    if not request.can_read_body:
        return {}
    try:
        data = await request.json()
    except Exception as e:
        raise BadRequest("body must be JSON") from e
    if not isinstance(data, dict):
        raise BadRequest("body must be a JSON object")
    return data


def _file_from(request, body: dict, key: str = "path") -> str:
    """A local path (only from this machine) or an uploaded image_b64 + filename."""
    if body.get("image_b64"):
        try:
            raw = base64.b64decode(body["image_b64"], validate=True)
        except (binascii.Error, ValueError) as e:
            raise BadRequest("image_b64 is not valid base64") from e
        if len(raw) > MAX_UPLOAD:
            raise BadRequest("image is larger than 20 MB")
        d = paths.state_dir() / "uploads"
        d.mkdir(parents=True, exist_ok=True)
        name = Path(str(body.get("filename") or "upload.gif")).name
        p = d / f"{int(time.time() * 1000)}-{name}"
        p.write_bytes(raw)
        return str(p)
    if body.get(key):
        if not _is_loopback(request):
            raise BadRequest("file paths are only accepted from this computer; upload image_b64 instead")
        return str(body[key])
    raise BadRequest("give image_b64 + filename (or path, from this computer)")


def create_app(service: Service, token: str = "") -> web.Application:
    app = web.Application(middlewares=[_browser_guard(token), _auth(token), _errors], client_max_size=MAX_UPLOAD * 2)
    r = web.RouteTableDef()

    @r.get("/v1/status")
    async def status(request):
        return web.json_response(service.status())

    @r.post("/v1/overlay")
    async def overlay(request):
        b = await _body(request)
        op = b.pop("op", None)
        secs = float(b.pop("secs", 8) or 8)
        if op == "show":
            b["path"] = _file_from(request, b)
            b.pop("image_b64", None)
        await service.overlay(op, b, secs)
        return web.json_response({"ok": True})

    @r.put("/v1/mode")
    async def mode(request):
        b = await _body(request)
        kind = b.get("kind")
        if kind == "show":
            b["path"] = _file_from(request, b)
            b.pop("image_b64", None)
        elif kind in ("gallery", "playlist"):
            items = b.get("items") or []
            if items and not _is_loopback(request):
                raise BadRequest("file paths are only accepted from this computer; use uploads")
            for up in b.pop("uploads", []) or []:
                items.append(_file_from(request, up))
            b["items"] = items
        applied = await service.set_mode(b)
        return web.json_response({"ok": True, "applied": applied})

    @r.put("/v1/idle")
    async def idle(request):
        b = await _body(request)
        service.set_idle(b.get("kind"), b.get("after_min"))
        return web.json_response({"ok": True})

    @r.put("/v1/clock-style")
    async def clock_style(request):
        service.set_clock_style((await _body(request)).get("style"))
        return web.json_response({"ok": True})

    @r.put("/v1/brightness")
    async def brightness(request):
        b = await _body(request)
        await service.set_brightness(b.get("level"), b.get("mode"))
        return web.json_response({"ok": True})

    @r.get("/v1/gallery")
    async def gallery(request):
        return web.json_response({"items": service.gallery_list()})

    @r.post("/v1/gallery/remove")
    async def gallery_remove(request):
        slots = (await _body(request)).get("slots")
        if not isinstance(slots, list) or not slots or not all(isinstance(x, int) for x in slots):
            raise BadRequest("slots must be a list of slot numbers, e.g. [2, 5]")
        await service.gallery_remove(slots)
        return web.json_response({"ok": True})

    @r.post("/v1/live")
    async def live_start(request):
        await service.live_start((await _body(request)).get("owner"))
        return web.json_response({"ok": True})

    @r.post("/v1/live/pixels")
    async def live_pixels(request):
        b = await _body(request)
        if not isinstance(b.get("pixels"), list):
            raise BadRequest('pixels must be a list like [[x, y, "ff0000"], ...]')
        await service.live_pixels(str(b.get("owner")), b["pixels"])
        return web.json_response({"ok": True})

    @r.post("/v1/live/stop")
    async def live_stop(request):
        await service.live_stop(str((await _body(request)).get("owner")))
        return web.json_response({"ok": True})

    @r.put("/v1/power")
    async def power(request):
        await service.set_power(bool((await _body(request)).get("on", True)))
        return web.json_response({"ok": True})

    @r.post("/v1/layers/{name}")
    async def set_layer(request):
        b = await _body(request)
        name = request.match_info["name"]
        try:
            data = base64.b64decode(b["gif_b64"], validate=True)
        except (binascii.Error, ValueError, KeyError) as e:
            raise BadRequest("gif_b64 (base64 GIF from pixowl.render) is required") from e
        service.set_layer(name, Layer(name, str(b.get("key") or hash(data)), data, bool(b.get("attention")),
                                      bool(b.get("active", True)), int(b.get("priority", 0))))
        return web.json_response({"ok": True})

    @r.delete("/v1/layers/{name}")
    async def del_layer(request):
        service.set_layer(request.match_info["name"], None)
        return web.json_response({"ok": True})

    @r.post("/v1/service/{action}")
    async def svc_action(request):
        action = request.match_info["action"]
        if action == "pause":
            await service.pause()
        elif action == "resume":
            await service.resume()
        elif action == "stop":
            service.stopping = True
        else:
            raise BadRequest("action must be pause, resume or stop")
        return web.json_response({"ok": True})

    app.add_routes(r)
    return app


async def serve(service: Service, host: str, port: int, token: str) -> web.AppRunner:
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host == "localhost"
    if not loopback and not token:
        raise ValueError(f"refusing to listen on {host} without api.token set in config.toml")
    runner = web.AppRunner(create_app(service, token))
    await runner.setup()
    await web.TCPSite(runner, host, port).start()
    return runner
