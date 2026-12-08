"""`pixowl` — bring an iPixel 32x32 LED panel to life. See docs/cli.md."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from pixowl import config as cfgmod
from pixowl.client import Client, PixowlError

IMAGE_EXTS = (".gif", ".png", ".jpg", ".jpeg", ".webp", ".bmp")
EPILOG = """examples:
  pixowl setup                                 find your panel and save it
  pixowl say "lunch is here" --color ff8800    scroll a message
  pixowl show ~/Pictures/cat.gif --knockout    show a GIF for a few seconds
  pixowl mode gallery ~/Pictures/pixel/ --every 30 --knockout
                                              save up to 29 images onto the panel; it rotates them itself
  pixowl mode clock --style custom             pin pixowl's own clock face
  pixowl idle gallery                          what to fall back to when add-ons go quiet
  pixowl off / pixowl on                        LEDs dark / back on

Quick commands (say, emoji, show, effect, clock) play for a few seconds, then the panel
goes back. Add --secs 0 to keep one up until something else is pinned.
Every command explains itself: pixowl COMMAND --help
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


ANIMS = ("scroll_left", "static", "blink", "fade", "snowflake", "scroll_up")
KEEP = "seconds to show it, then the panel goes back; 0 = keep it up until something else is pinned"


class _Help(argparse.RawDescriptionHelpFormatter):
    """Keeps our line breaks and adds "(default: X)" to options that have a meaningful default."""

    def _get_help_string(self, action):
        h = action.help or ""
        d = action.default
        if (action.option_strings and d not in (None, False, argparse.SUPPRESS) and "default" not in h):
            h += f" (default: {d})"
        return h


def _cmd(sub, name: str, help: str, description: str = "", examples: str = ""):
    epilog = "examples:\n" + examples.strip("\n") if examples else None
    return sub.add_parser(name, help=help, description=(description or help), epilog=epilog,
                          formatter_class=_Help)


def _effect_names() -> tuple[str, ...]:
    from pixowl.render.effects import EFFECTS
    return EFFECTS


def build_parser() -> argparse.ArgumentParser:
    effects = _effect_names()
    ap = argparse.ArgumentParser(prog="pixowl", description=__doc__, epilog=EPILOG, formatter_class=_Help)
    sub = ap.add_subparsers(dest="cmd", metavar="command")

    _cmd(sub, "setup", "find your panel over Bluetooth and save it",
         "Scan for nearby panels, pick one, and save its address to the config.\n"
         "Close the phone app first: only one app can hold the panel's Bluetooth link.",
         "  pixowl setup")
    p = _cmd(sub, "status", "what the panel and service are doing",
             "Show the connection, what's on screen, the pinned mode, the fallback screen, brightness and add-ons.",
             "  pixowl status\n  pixowl status --json")
    p.add_argument("--json", action="store_true", help="print the raw status as JSON")

    def text_opts(p):
        p.add_argument("--color", default="ffffff", metavar="HEX", help="text colour as hex, e.g. ff8800")
        p.add_argument("--rainbow", type=int, default=0, choices=range(0, 10), metavar="0-9",
                       help="rainbow colour mode; 0 = off (use --color), 1-9 = the panel's rainbow styles")
        p.add_argument("--anim", default="scroll_left", choices=ANIMS, metavar="NAME",
                       help="how the text moves: " + ", ".join(ANIMS))
        p.add_argument("--speed", type=int, default=75, choices=range(0, 101), metavar="0-100",
                       help="animation speed, higher is faster")
        p.add_argument("--bg", metavar="HEX", help="background colour as hex (default: black)")

    p = _cmd(sub, "say", "show a message",
             "Scroll (or flash) a text message, then go back to what was showing.",
             '  pixowl say "lunch is here"\n'
             '  pixowl say "OPEN" --anim static --color 28e678 --secs 0     stays up until changed\n'
             '  pixowl say "party" --rainbow 3 --speed 90\n'
             '  pixowl say "HALF OFF RUGS" --fit --secs 0    sits still: smaller letters, several lines')
    p.add_argument("text", help="the message; quote it if it has spaces")
    text_opts(p)
    p.add_argument("--fit", action="store_true",
                   help="draw it to fit the panel without scrolling (smaller letters or several lines, "
                        "in capitals; scrolls anyway if it can't fit; at most 40 characters). "
                        "Uses --color, or any --rainbow for rainbow letters")
    p.add_argument("--secs", type=float, help=KEEP + " (default: long enough to read it)")

    p = _cmd(sub, "emoji", "show one big emoji",
             "Draw a single emoji with the panel's own font, then go back.",
             "  pixowl emoji 🎉\n  pixowl emoji 🦉 --secs 0      stays up until changed")
    p.add_argument("emoji", help="one emoji character, e.g. 🎉")
    p.add_argument("--secs", type=float, default=6, help=KEEP)

    p = _cmd(sub, "show", "show an image or GIF",
             "Show a picture or animated GIF (PNG, JPEG, GIF, WebP, BMP), scaled to 32x32.\n"
             "Big files are shrunk and re-encoded first.",
             "  pixowl show ~/Pictures/cat.gif\n"
             "  pixowl show logo.png --fit --secs 0          letterboxed, stays up until changed\n"
             "  pixowl show sticker.png --knockout           drop a plain background")
    p.add_argument("file", help="path to the image or GIF")
    p.add_argument("--fit", action="store_true", help="letterbox the whole picture instead of cropping to fill")
    p.add_argument("--knockout", action="store_true", help="turn a solid background colour black")
    p.add_argument("--secs", type=float, default=10, help=KEEP)

    p = _cmd(sub, "effect", "a full-screen animated effect",
             "Play one of pixowl's built-in effects. Names: " + ", ".join(effects) + ".\n"
             "Preview them without a panel: pixowl preview NAME out.png",
             "  pixowl effect fire\n  pixowl effect starfield --secs 0      stays up until changed")
    p.add_argument("name", choices=effects, metavar="NAME", help="one of: " + ", ".join(effects))
    p.add_argument("--secs", type=float, default=10, help=KEEP)

    style_help = "clock face: 0-8 are the panel's built-in faces, custom is pixowl's own (default: clock-style setting)"
    p = _cmd(sub, "clock", "show a clock",
             "Show a clock. The panel keeps time itself; pixowl sets it on every connect.",
             "  pixowl clock\n  pixowl clock --style 3 --secs 0      stays up until changed\n"
             "  pixowl clock-style custom             change the default face")
    p.add_argument("--style", type=_style, metavar="0-8|custom", help=style_help)
    p.add_argument("--secs", type=float, default=15, help=KEEP)

    kinds = ["auto", "owl", "clock", "gallery", "show", "playlist", "effect", "say", "emoji"]
    p = _cmd(sub, "mode", "pin what the panel shows until changed",
             "Pin something so it stays up instead of the normal (auto) behaviour.\n"
             "Nothing is pinned by default; pixowl unpin goes back to that. With no KIND, print what's pinned.\n\n"
             "  auto       default: add-on screens (e.g. Claude sessions), then the fallback (pixowl idle)\n"
             "  owl        the owl, right now\n"
             "  clock      a clock (--style)\n"
             "  show       one image or GIF: pixowl mode show FILE\n"
             "  gallery    up to 29 images saved ON the panel; it rotates them itself, even with\n"
             "             the computer asleep or the panel unplugged and replugged.\n"
             "             With no files, play the gallery that's already on the panel\n"
             "  playlist   any number of images, rotated by this computer (it must stay awake)\n"
             "  effect     one of: " + ", ".join(effects) + "\n"
             "  say        a message: pixowl mode say TEXT (text options as in `pixowl say`)\n"
             "  emoji      one emoji: pixowl mode emoji 🦉\n\n"
             "Quick commands with --secs 0 (say, emoji, show, effect, clock) do the same as pinning.\n"
             "Attention screens (e.g. a Claude session that needs you) still break through.",
             "  pixowl mode gallery ~/Pictures/pixel/ --every 30 --knockout\n"
             "  pixowl mode gallery                  play the gallery already on the panel\n"
             "  pixowl mode gallery new.gif --add\n"
             "  pixowl mode owl\n"
             "  pixowl mode effect fire\n"
             "  pixowl mode auto                     back to normal")
    p.add_argument("kind", nargs="?", choices=kinds, metavar="KIND", help="one of: " + ", ".join(kinds))
    p.add_argument("args", nargs="*", metavar="ARG",
                   help="files/folders (show, gallery, playlist), an effect name, the text, or the emoji")
    p.add_argument("--every", type=float, default=30, help="gallery/playlist: seconds per item (minimum 5)")
    p.add_argument("--shuffle", action="store_true", help="gallery/playlist: shuffle the order")
    p.add_argument("--knockout", action="store_true", help="turn a solid background colour black")
    p.add_argument("--fit", action="store_true", help="letterbox instead of cropping to fill")
    p.add_argument("--tempo", type=float, help="gallery/playlist: animation speed, 0.6 = slower, 1 = as made")
    p.add_argument("--add", action="store_true", help="add to the gallery on the panel (or the current playlist); without it, the files you give replace it")
    p.add_argument("--style", type=_style, metavar="0-8|custom", help="clock: " + style_help)
    text_opts(p)

    _cmd(sub, "unpin", "back to normal: stop showing the pinned thing",
         "Go back to auto, the default: add-on screens (e.g. Claude sessions) while they're active,\n"
         "then the fallback screen (pixowl idle). Same as pixowl mode auto.", "  pixowl unpin")

    p = _cmd(sub, "gallery", "list, add to, remove from or play the images saved on the panel",
             "The gallery is up to 29 images saved on the panel itself. The panel plays them in slot\n"
             "order on its own, even with this computer asleep.\n\n"
             "  (nothing)        list what's in each slot\n"
             "  play             show the gallery (same as pixowl mode gallery)\n"
             "  add FILES        upload into free slots; the others stay as they are\n"
             "  remove SLOT...   delete images by slot number; nothing else is re-uploaded\n\n"
             "To replace the whole gallery: pixowl mode gallery FILES/FOLDERS",
             "  pixowl gallery\n  pixowl gallery remove 3\n  pixowl gallery add ~/Pictures/new.gif --knockout\n"
             "  pixowl gallery play")
    p.add_argument("action", nargs="?", choices=["list", "play", "add", "remove"], metavar="ACTION",
                   help="list (default), play, add or remove")
    p.add_argument("args", nargs="*", metavar="ARG", help="add: files/folders; remove: slot numbers")
    p.add_argument("--every", type=float, default=30, help="add: seconds each new image shows (minimum 5)")
    p.add_argument("--knockout", action="store_true", help="add: turn a solid background colour black")
    p.add_argument("--fit", action="store_true", help="add: letterbox instead of cropping to fill")
    p.add_argument("--tempo", type=float, help="add: animation speed, 0.6 = slower, 1 = as made")

    p = _cmd(sub, "idle", "what the panel falls back to when add-ons go quiet: owl, clock or gallery",
             "Choose the fallback screen and how long to wait for it.\n\n"
             "Add-on screens (e.g. Claude sessions) show while something is happening. When none has\n"
             "had activity for --after minutes (e.g. every session finished), the panel falls back to\n"
             "this screen. With no add-on screens at all, it shows right away.\n"
             "Pinning something (pixowl mode …) overrides both until pixowl unpin.\n"
             "With no arguments, print the current choice. gallery needs a saved gallery.",
             "  pixowl idle gallery              fall back to the gallery saved on the panel\n"
             "  pixowl idle clock --after 5      the clock, 5 minutes after the last activity\n"
             "  pixowl idle --after 0            fall back as soon as sessions finish\n"
             "  pixowl idle")
    p.add_argument("kind", nargs="?", choices=["owl", "clock", "gallery"], metavar="KIND",
                   help="the fallback screen: owl, clock or gallery")
    p.add_argument("--after", type=float, metavar="MIN",
                   help="minutes without add-on activity before falling back; 0 = right away (default: 10)")
    p = _cmd(sub, "clock-style", "default clock face: 0-8 (built in) or custom",
             "Set the clock face used when no --style is given. With no STYLE, print it.\n"
             "0-8 are drawn by the panel; custom is pixowl's own face, re-sent every 10 minutes.\n"
             "See the built-in faces by trying them: pixowl clock --style 4",
             "  pixowl clock-style 3\n  pixowl clock-style custom")
    p.add_argument("style", nargs="?", type=_style, metavar="0-8|custom", help="the face to use by default")
    p = _cmd(sub, "brightness", "0-100, or auto/manual",
             "Set the LED brightness. With no VALUE, print it.\n"
             "auto lets a brightness add-on (e.g. macos_light) follow the room; manual stops that.",
             "  pixowl brightness 40\n  pixowl brightness auto")
    p.add_argument("value", nargs="?", metavar="VALUE", help="0-100, auto or manual")
    _cmd(sub, "on", "turn the LEDs on", "Turn the LEDs back on.", "  pixowl on")
    _cmd(sub, "off", "turn the LEDs off (nothing is lost)",
         "Turn the LEDs off. They stay off (add-ons and the fallback screen won't wake them) until\n"
         "pixowl on, or a display command you run (say, show, mode …). Nothing is lost. If the\n"
         "Bluetooth link drops (unplugging turns the panel back on), pixowl forgets off.", "  pixowl off")
    p = _cmd(sub, "preview", "render owl/clock/an effect to a PNG contact sheet",
             "Draw frames to a PNG so you can see them without a panel.\n"
             "WHAT is owl, clock, or an effect: " + ", ".join(effects) + ".",
             "  pixowl preview owl owl.png\n  pixowl preview fire fire.png")
    p.add_argument("what", metavar="WHAT", help="owl, clock, or an effect name")
    p.add_argument("out", metavar="OUT.png", help="where to write the PNG")
    _cmd(sub, "web", "the link to the web app (for phones on the same Wi-Fi)",
         "Print the address of the web app: what's showing, everything saved, messages and pictures.\n"
         "On a network ([api] host = \"0.0.0.0\" and a token in config.toml) the link carries the\n"
         "key, so share it only with people who may change the panel.", "  pixowl web")

    p = _cmd(sub, "service", "run/install/stop the background service",
             "The service owns the Bluetooth link; every other command talks to it and starts it if needed.\n\n"
             "  run        run in the foreground (what the login service runs)\n"
             "  install    start at login (launchd on macOS, systemd user unit on Linux)\n"
             "  uninstall  stop starting at login\n"
             "  status     is it installed and running?\n"
             "  logs       print the recent log\n"
             "  pause      release Bluetooth so the phone app can connect\n"
             "  resume     take Bluetooth back\n"
             "  stop       stop the running service",
             "  pixowl service install\n  pixowl service pause")
    p.add_argument("action", choices=["run", "install", "uninstall", "status", "logs", "pause", "resume", "stop"],
                   metavar="ACTION", help="run, install, uninstall, status, logs, pause, resume or stop")

    from pixowl.addons import cli_registrars
    for register in cli_registrars():
        try:
            register(sub)
        except Exception:
            pass
    return ap


def _print_status(st: dict) -> None:
    pin = st.get("pinned") or {}
    dropped = st.get("link_dropped_at")
    if dropped:
        at = time.strftime("%H:%M", time.localtime(dropped))
        panel = (f"{'reconnected' if st.get('connected') else 'not connected'} — the Bluetooth link dropped "
                 f"at {at}. pixowl hasn't sent anything since. It reconnects when there's something new to show (your next command or an add-on change).")
        showing = (f"unknown since {at}: the last thing sent, or its saved gallery if the panel "
                   "was unplugged")
    else:
        panel = (f"{'connected' if st.get('connected') else 'not connected'}"
                 + (" — the panel answered just now" if st.get("connected") and st.get("link_checked_at")
                    and time.time() - st["link_checked_at"] < 10 else "")
                 + (" (paused)" if st.get("paused") else "")
                 + (" — LEDs off, `pixowl on` to wake" if st.get("power") == "off" else ""))
        showing = st.get('showing') or st.get('screen') or '-'
    lines = [
        f"panel      {panel}",
        f"showing    {showing}",
        "pinned     " + (f"{pin.get('kind')} — pixowl unpin to go back to auto" if pin.get("kind", "auto") != "auto"
                         else "nothing (auto): add-on screens, then the fallback"),
        f"fallback   {st.get('idle')} after {st.get('idle_after_min', 10):g} min without add-on activity",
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


def _friendly(e: PixowlError) -> str:
    if e.status == 409 and str(e) == "paused":
        return "pixowl is paused — run `pixowl service resume`"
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
    except PixowlError as e:
        print(f"pixowl: {_friendly(e)}", file=sys.stderr)
        return 1
    except (ValueError, FileNotFoundError) as e:
        print(f"pixowl: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def _dispatch(a, cfg) -> int:
    cmd = a.cmd
    if cmd == "setup":
        from pixowl.setup import run_setup
        return run_setup(cfg, _client(cfg))
    if cmd == "preview":
        return _preview(a.what, a.out)
    if cmd == "service":
        return _service(a.action, cfg)
    if cmd == "web":
        return _web(cfg)
    if getattr(a, "addon_handler", None):
        return a.addon_handler(a, cfg) or 0

    c = _client(cfg)
    c.ensure_service()
    if cmd == "status":
        st = c.request("GET", "/v1/status?check=1")
        print(json.dumps(st, indent=2)) if a.json else _print_status(st)
        return 0
    if cmd in ("say", "emoji", "show", "effect", "clock") and a.secs == 0:
        return _pin_quick(a, c)
    if cmd == "say" and a.fit:
        c.request("POST", "/v1/overlay", {"op": "message", **_message_body(a),
                                          "secs": a.secs or max(6.0, len(a.text) * 0.55)})
    elif cmd == "say":
        body = {"op": "say", "text": a.text, "color": _hex(a.color), "rainbow": a.rainbow, "anim": a.anim,
                "speed": a.speed, "secs": a.secs or max(6.0, len(a.text) * 0.55)}
        if a.bg:
            body["bg"] = _hex(a.bg)
        c.request("POST", "/v1/overlay", body)
    elif cmd == "emoji":
        c.request("POST", "/v1/overlay", {"op": "emoji", "text": a.emoji, "secs": a.secs})
    elif cmd == "show":
        c.request("POST", "/v1/overlay", timeout=180, body={"op": "show", "path": _files([a.file])[0], "fit": "fit" if a.fit else "crop",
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
        elif a.kind == "emoji":
            body["text"] = " ".join(a.args)
        elif a.kind == "say":
            body.update(text=" ".join(a.args), color=_hex(a.color), rainbow=a.rainbow, anim=a.anim, speed=a.speed)
        elif a.kind == "clock" and a.style is not None:
            body["style"] = a.style
        r = c.request("PUT", "/v1/mode", body, timeout=3600)   # a gallery upload runs ~5 KB/s
        print(f"mode → {a.kind}" + ("" if r.get("applied", True) else " (saved; the panel isn't reachable right now)"))
        return 0
    elif cmd == "unpin":
        c.request("PUT", "/v1/mode", {"kind": "auto"})
        print("unpinned — back to auto")
        return 0
    elif cmd == "gallery":
        return _gallery(a, c)
    elif cmd == "idle":
        if not a.kind and a.after is None:
            st = c.request("GET", "/v1/status")
            print(f"falls back to {st.get('idle')} after {st.get('idle_after_min', 10):g} min without add-on activity")
            return 0
        body = {"kind": a.kind} if a.kind else {}
        if a.after is not None:
            body["after_min"] = a.after
        c.request("PUT", "/v1/idle", body)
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


def _gallery(a, c) -> int:
    act = a.action or "list"
    if act == "list":
        items = c.request("GET", "/v1/gallery").get("items") or []
        if not items:
            print("no gallery saved on the panel yet — pixowl mode gallery FILES/FOLDERS")
        for it in items:
            print(f"{it['slot']:>3}  {it.get('name') or '(unknown file)'}")
        return 0
    if act == "play":
        c.request("PUT", "/v1/mode", {"kind": "gallery"})
    elif act == "remove":
        try:
            slots = [int(x) for x in a.args]
        except ValueError:
            raise ValueError("remove takes slot numbers, e.g. pixowl gallery remove 3") from None
        if not slots:
            raise ValueError("which slot? see the numbers in pixowl gallery")
        c.request("POST", "/v1/gallery/remove", {"slots": slots})
    else:
        if not a.args:
            raise ValueError("add which files? e.g. pixowl gallery add ~/Pictures/new.gif")
        body = {"kind": "gallery", "items": _files(a.args), "add": True, "every": a.every,
                "knockout": a.knockout, "fit": "fit" if a.fit else "crop"}
        if a.tempo is not None:
            body["tempo"] = a.tempo
        r = c.request("PUT", "/v1/mode", body, timeout=3600)   # uploads run ~5 KB/s
        if not r.get("applied", True):
            print("saved; it will upload when the panel is reachable")
            return 0
    print("ok")
    return 0


def _lan_names() -> list[str]:
    """This computer's name on the local network and its LAN address (best effort)."""
    import socket
    names = []
    host = socket.gethostname()
    if host:
        names.append(host if host.endswith(".local") else f"{host}.local")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))          # picks the outgoing interface; sends nothing
            names.append(s.getsockname()[0])
    except OSError:
        pass
    return names


def _web(cfg) -> int:
    api_cfg = cfg["api"]
    host, port, token = str(api_cfg.get("host", "127.0.0.1")), int(api_cfg.get("port", 7695)), api_cfg.get("token", "")
    if host in ("127.0.0.1", "localhost", "::1"):
        print(f"http://127.0.0.1:{port}/")
        print("Only this computer can open it. For phones, set [api] host = \"0.0.0.0\" and a token in "
              "config.toml, then restart the service.")
        return 0
    key = f"#key={token}" if token else ""
    names = [host] if host not in ("0.0.0.0", "::") else _lan_names()
    for n in names:
        print(f"http://{n}:{port}/{key}")
    print("Anyone with this link can change the panel; the key is remembered by their browser.")
    return 0


def _message_body(a) -> dict:
    return {"text": a.text, "color": "rainbow" if a.rainbow else _hex(a.color), "style": "fit"}


def _pin_quick(a, c) -> int:
    """`--secs 0` on a quick command: pin it instead of timing out."""
    body: dict = {"kind": a.cmd}
    if a.cmd == "say" and a.fit:
        body = {"kind": "message", **_message_body(a)}
    elif a.cmd == "say":
        body.update(text=a.text, color=_hex(a.color), rainbow=a.rainbow, anim=a.anim, speed=a.speed)
        if a.bg:
            body["bg"] = _hex(a.bg)
    elif a.cmd == "emoji":
        body["text"] = a.emoji
    elif a.cmd == "show":
        body.update(path=_files([a.file])[0], knockout=a.knockout, fit="fit" if a.fit else "crop")
    elif a.cmd == "effect":
        body["name"] = a.name
    elif a.style is not None:
        body["style"] = a.style
    r = c.request("PUT", "/v1/mode", body, timeout=180)
    print(f"pinned {a.cmd} — `pixowl mode auto` puts things back"
          + ("" if r.get("applied", True) else " (saved; the panel isn't reachable right now)"))
    return 0


def _preview(what: str, out: str) -> int:
    from pixowl.render import clockface, effects, owl, preview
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


def _sleep(secs: float) -> None:
    import time
    time.sleep(secs)


def _service(action: str, cfg: dict) -> int:
    if action == "run":
        from pixowl.runner import run_service
        return run_service()
    if action in ("install", "uninstall", "status", "logs"):
        from pixowl import servicemgr
        if action == "install":
            servicemgr.install(); print("pixowl will now start at login")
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
            for _ in range(50):                   # don't return while the old one still answers
                if not c.reachable():
                    break
                _sleep(0.2)
        print("stopped")
        return 0
    c.ensure_service()
    c.request("POST", f"/v1/service/{action}")
    print("paused — Bluetooth released" if action == "pause" else "resumed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
