"""`glowl` — bring an iPixel 32x32 LED panel to life. See docs/cli.md."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from glowl import config as cfgmod
from glowl.client import Client, GlowlError

IMAGE_EXTS = (".gif", ".png", ".jpg", ".jpeg", ".webp", ".bmp")
EPILOG = """examples:
  glowl setup                                 find your panel and save it
  glowl say "lunch is here" --color ff8800    scroll a message
  glowl show ~/Pictures/cat.gif --knockout    show a GIF for a few seconds
  glowl mode gallery ~/Pictures/pixel/ --every 30 --knockout
                                              save up to 30 images onto the panel; it rotates them itself
  glowl mode clock --style custom             pin glowl's own clock face
  glowl idle owl                              what shows when nothing is happening
  glowl off / glowl on                        LEDs dark / back on
"""


def _client(cfg: dict) -> Client:
    host = cfg["api"]["host"]
    host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    return Client(f"http://{host}:{cfg['api']['port']}", cfg["api"].get("token", ""))


def _hex(s: str | None) -> str | None:
    return s.lstrip("#").lower() if s else s


def _files(args: list[str]) -> list[str]:
    out = []
    for a in args:
        p = Path(a).expanduser().resolve()
        if p.is_dir():
            out += sorted(str(f) for f in p.iterdir() if f.suffix.lower() in IMAGE_EXTS)
        else:
            out.append(str(p))
    return out


def _style(v: str):
    return v if v == "custom" else int(v)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="glowl", description=__doc__, epilog=EPILOG,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", metavar="command")

    sub.add_parser("setup", help="find your panel over Bluetooth and save it")
    p = sub.add_parser("status", help="what the panel and service are doing")
    p.add_argument("--json", action="store_true")

    def text_opts(p):
        p.add_argument("--color", default="ffffff", help="hex colour, e.g. ff8800")
        p.add_argument("--rainbow", type=int, default=0, help="rainbow mode 1-9")
        p.add_argument("--anim", default="scroll_left", help="scroll_left|static|blink|fade|snowflake|scroll_up")
        p.add_argument("--speed", type=int, default=75)
        p.add_argument("--bg", help="background hex colour")

    p = sub.add_parser("say", help="show a message for a few seconds")
    p.add_argument("text"); text_opts(p); p.add_argument("--secs", type=float)
    p = sub.add_parser("emoji", help="one big emoji")
    p.add_argument("emoji"); p.add_argument("--secs", type=float, default=6)
    p = sub.add_parser("show", help="show an image or GIF for a few seconds")
    p.add_argument("file"); p.add_argument("--fit", action="store_true", help="letterbox instead of crop")
    p.add_argument("--knockout", action="store_true", help="black out a solid background")
    p.add_argument("--secs", type=float, default=10)
    p = sub.add_parser("effect", help="a full-screen effect for a few seconds")
    p.add_argument("name"); p.add_argument("--secs", type=float, default=10)
    p = sub.add_parser("clock", help="show a clock for a few seconds")
    p.add_argument("--style", type=_style); p.add_argument("--secs", type=float, default=15)

    p = sub.add_parser("mode", help="pin what the panel shows until changed")
    p.add_argument("kind", nargs="?", choices=["auto", "clock", "gallery", "show", "playlist", "effect", "say"])
    p.add_argument("args", nargs="*", help="files/folders (gallery, playlist, show), effect name, or text")
    p.add_argument("--every", type=float, default=30, help="seconds per item")
    p.add_argument("--shuffle", action="store_true")
    p.add_argument("--knockout", action="store_true")
    p.add_argument("--fit", action="store_true")
    p.add_argument("--tempo", type=float, help="animation speed, 0.6 = lazier")
    p.add_argument("--add", action="store_true", help="append to the current gallery/playlist")
    p.add_argument("--style", type=_style, help="clock style 0-8 or custom")
    text_opts(p)

    p = sub.add_parser("idle", help="what shows when nothing is happening: owl, clock or gallery")
    p.add_argument("kind", nargs="?", choices=["owl", "clock", "gallery"])
    p = sub.add_parser("clock-style", help="default clock face: 0-8 (built in) or custom")
    p.add_argument("style", nargs="?", type=_style)
    p = sub.add_parser("brightness", help="0-100, or auto/manual")
    p.add_argument("value", nargs="?")
    sub.add_parser("on", help="turn the LEDs on")
    sub.add_parser("off", help="turn the LEDs off (nothing is lost)")
    p = sub.add_parser("preview", help="render owl/clock/an effect to a PNG contact sheet")
    p.add_argument("what"); p.add_argument("out")
    p = sub.add_parser("service", help="run/install/stop the background service")
    p.add_argument("action", choices=["run", "install", "uninstall", "status", "logs", "pause", "resume", "stop"])
    p = sub.add_parser("migrate", help="import settings from the old claude_pixel setup")
    p.add_argument("--from", dest="src", default=str(Path.home() / ".claude" / "pixel" / "config.json"))
    p.add_argument("--dry-run", action="store_true")

    from glowl.addons import cli_registrars
    for register in cli_registrars():
        try:
            register(sub)
        except Exception:
            pass
    return ap


def _print_status(st: dict) -> None:
    pin = st.get("pinned") or {}
    lines = [
        f"panel      {'connected' if st.get('connected') else 'not connected'}"
        + (" (paused)" if st.get("paused") else ""),
        f"showing    {st.get('screen') or '-'}",
        f"pinned     {pin.get('kind', 'auto')}",
        f"idle       {st.get('idle')}",
        f"brightness {st.get('brightness')} ({st.get('brightness_mode', 'manual')})",
    ]
    if st.get("gallery_count"):
        lines.append(f"gallery    {st['gallery_count']} items on the panel")
    for k, v in (st.get("addons") or {}).items():
        lines.append(f"add-on     {k}: {v}")
    for k, v in (st.get("addon_errors") or {}).items():
        lines.append(f"add-on     {k}: failed — {v}")
    if st.get("error"):
        lines.append(f"problem    {st['error']}")
    for w in st.get("warnings") or []:
        lines.append(f"warning    {w}")
    print("\n".join(lines))


def _friendly(e: GlowlError) -> str:
    if e.status == 409:
        return "glowl is paused — run `glowl service resume`"
    if e.status == 503:
        return "panel not reachable — is it powered on, nearby, and is the phone app closed?"
    return str(e)


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 0
    cfg = cfgmod.load_config()
    try:
        return _dispatch(a, cfg)
    except GlowlError as e:
        print(f"glowl: {_friendly(e)}", file=sys.stderr)
        return 1
    except (ValueError, FileNotFoundError) as e:
        print(f"glowl: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def _dispatch(a, cfg) -> int:
    cmd = a.cmd
    if cmd == "setup":
        from glowl.setup import run_setup
        return run_setup(cfg, _client(cfg))
    if cmd == "preview":
        return _preview(a.what, a.out)
    if cmd == "migrate":
        from glowl.migrate import migrate
        print(json.dumps(migrate(Path(a.src).expanduser(), dry_run=a.dry_run), indent=2))
        return 0
    if cmd == "service":
        return _service(a.action, cfg)
    if getattr(a, "addon_handler", None):
        return a.addon_handler(a, cfg) or 0

    c = _client(cfg)
    c.ensure_service()
    if cmd == "status":
        st = c.request("GET", "/v1/status")
        print(json.dumps(st, indent=2)) if a.json else _print_status(st)
        return 0
    if cmd == "say":
        body = {"op": "say", "text": a.text, "color": _hex(a.color), "rainbow": a.rainbow, "anim": a.anim,
                "speed": a.speed, "secs": a.secs or max(6.0, len(a.text) * 0.55)}
        if a.bg:
            body["bg"] = _hex(a.bg)
        c.request("POST", "/v1/overlay", body)
    elif cmd == "emoji":
        c.request("POST", "/v1/overlay", {"op": "emoji", "text": a.emoji, "secs": a.secs})
    elif cmd == "show":
        c.request("POST", "/v1/overlay", {"op": "show", "path": _files([a.file])[0], "fit": "fit" if a.fit else "crop",
                                          "knockout": a.knockout, "secs": a.secs})
    elif cmd == "effect":
        c.request("POST", "/v1/overlay", {"op": "effect", "name": a.name, "secs": a.secs})
    elif cmd == "clock":
        body = {"op": "clock", "secs": a.secs}
        if a.style is not None:
            body["style"] = a.style
        c.request("POST", "/v1/overlay", body)
    elif cmd == "mode":
        if not a.kind:
            print(json.dumps(c.request("GET", "/v1/status").get("pinned"), indent=2))
            return 0
        body: dict = {"kind": a.kind}
        if a.kind in ("gallery", "playlist"):
            body.update(items=_files(a.args), every=a.every, knockout=a.knockout, fit="fit" if a.fit else "crop",
                        shuffle=a.shuffle, add=a.add)
            if a.tempo is not None:
                body["tempo"] = a.tempo
        elif a.kind == "show":
            if not a.args:
                raise ValueError("mode show needs a file")
            body.update(path=_files(a.args[:1])[0], knockout=a.knockout, fit="fit" if a.fit else "crop")
        elif a.kind == "effect":
            body["name"] = a.args[0] if a.args else ""
        elif a.kind == "say":
            body.update(text=" ".join(a.args), color=_hex(a.color), rainbow=a.rainbow, anim=a.anim, speed=a.speed)
        elif a.kind == "clock" and a.style is not None:
            body["style"] = a.style
        r = c.request("PUT", "/v1/mode", body)
        print(f"mode → {a.kind}" + ("" if r.get("applied", True) else " (saved; the panel isn't reachable right now)"))
        return 0
    elif cmd == "idle":
        if not a.kind:
            print(c.request("GET", "/v1/status").get("idle"))
            return 0
        c.request("PUT", "/v1/idle", {"kind": a.kind})
    elif cmd == "clock-style":
        if a.style is None:
            print(c.request("GET", "/v1/status").get("clock_style"))
            return 0
        c.request("PUT", "/v1/clock-style", {"style": a.style})
    elif cmd == "brightness":
        if a.value is None:
            st = c.request("GET", "/v1/status")
            print(f"{st.get('brightness')} ({st.get('brightness_mode')})")
            return 0
        body = {"mode": a.value} if a.value in ("auto", "manual") else {"level": int(a.value)}
        c.request("PUT", "/v1/brightness", body)
    elif cmd in ("on", "off"):
        c.request("PUT", "/v1/power", {"on": cmd == "on"})
    print("ok")
    return 0


def _preview(what: str, out: str) -> int:
    from glowl.render import clockface, effects, owl, preview
    import time as _t
    if what == "owl":
        frames, _ = owl.owl_frames()
        preview.contact_sheet(frames, out, every=1)
    elif what == "clock":
        preview.contact_sheet([clockface.clock_frame(_t.time())], out, every=1)
    elif what in effects.EFFECTS:
        preview.contact_sheet(effects.effect_frames(what)[0], out)
    else:
        raise ValueError(f"preview what? owl, clock or one of: {', '.join(effects.EFFECTS)}")
    print(out)
    return 0


def _service(action: str, cfg: dict) -> int:
    if action == "run":
        from glowl.runner import run_service
        return run_service()
    if action in ("install", "uninstall", "status", "logs"):
        from glowl import servicemgr
        if action == "install":
            servicemgr.install(); print("glowl will now start at login")
        elif action == "uninstall":
            servicemgr.uninstall(); print("removed")
        elif action == "status":
            c = _client(cfg)
            print(f"installed: {servicemgr.is_installed()}\nrunning:   {c.reachable()}")
        else:
            print(servicemgr.logs())
        return 0
    c = _client(cfg)
    if action == "stop":
        if c.reachable():
            c.request("POST", "/v1/service/stop")
        print("stopped")
        return 0
    c.ensure_service()
    c.request("POST", f"/v1/service/{action}")
    print("paused — Bluetooth released" if action == "pause" else "resumed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
