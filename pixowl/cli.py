"""`pixowl` — bring an iPixel 32x32 LED panel to life. See docs/cli.md."""
from __future__ import annotations

import argparse
import base64
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from pixowl import config as cfgmod
from pixowl import paths
from pixowl.client import Client, PixowlError

IMAGE_EXTS = (".gif", ".png", ".jpg", ".jpeg", ".webp", ".bmp")
DEFAULT_PORT = 7695
EPILOG = """examples:
  pixowl setup                              find your panel and save it
  pixowl say "lunch is here" --color ff8800 a message (stays until you show something else)
  pixowl show ~/Pictures/cat.gif            save a picture and show it
  pixowl show cat dog fire                  several saved things take turns
  pixowl clock --style 8                    a clock, and face 8 from now on
  pixowl emoji 🎉 --for 6                    just for 6 seconds, then back
  pixowl auto                               back to normal
  pixowl list                               everything saved
  pixowl connect pixowl.local               drive a pixowl on another computer

Everything you show stays until you show something else or run pixowl auto.
Add --for SECONDS to show it briefly instead. Every command explains itself: pixowl COMMAND --help
"""


# ---------------------------------------------------------------- which pixowl we talk to
def _remote_path() -> Path:
    return paths.config_dir() / "remote.json"


def _remote() -> dict:
    """The pixowl on another computer this CLI drives ({"url"}), or {} for this one.
    Kept apart from config.toml: the local service rewrites that file and would drop it."""
    try:
        r = json.loads(_remote_path().read_text())
        return r if isinstance(r, dict) and r.get("url") else {}
    except (OSError, ValueError):
        return {}


def _client(cfg: dict) -> Client:
    """The service on this computer (setup, service, add-ons)."""
    host = cfg["api"]["host"]
    host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    return Client(f"http://{host}:{cfg['api']['port']}")


def _target(cfg: dict) -> Client:
    """Where display commands go: the connected remote pixowl, else this computer's (started if needed)."""
    r = _remote()
    if r:
        return Client(r["url"])
    c = _client(cfg)
    c.ensure_service()
    return c


def parse_link(link: str) -> str:
    """"http://pixowl.local:7695/" → "http://pixowl.local:7695". Like a browser, no port means the
    standard one: "pixowl.local" → "http://pixowl.local". Anything after the address (a path, an
    old "#key=…") is dropped."""
    link = link.strip()
    if "://" not in link:
        link = "http://" + link
    u = urlsplit(link)
    if not u.hostname:
        raise ValueError(f"not a pixowl address: {link}")
    host = f"[{u.hostname}]" if ":" in u.hostname else u.hostname
    port = f":{u.port}" if u.port else ""
    return f"{u.scheme}://{host}{port}"


# ---------------------------------------------------------------- small helpers
def _hex(s: str | None) -> str | None:
    return s.lstrip("#").lower() if s else s


def _files(arg: str) -> list[Path]:
    p = Path(arg).expanduser()
    if p.is_dir():
        return sorted(f for f in p.iterdir() if f.suffix.lower() in IMAGE_EXTS)
    return [p]


def _style(v: str):
    from pixowl.render.clockface import FACES
    return v if v in FACES else int(v)


def _sleep(secs: float) -> None:
    time.sleep(secs)


ANIMS = ("scroll_left", "static", "blink", "fade", "snowflake", "scroll_up")
FOR = "show it for this many seconds, then go back (default: it stays until you show something else)"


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

    # -------- connecting
    _cmd(sub, "setup", "find your panel over Bluetooth and save it",
         "Scan for nearby panels, pick one, and save it. Run this on the computer the panel is next to.\n"
         "Close the phone app first: only one app can hold the panel's Bluetooth link.",
         "  pixowl setup")
    p = _cmd(sub, "status", "what the panel and service are doing",
             "Show the connection, what's on screen, the fallback screen, brightness and add-ons.",
             "  pixowl status\n  pixowl status --json")
    p.add_argument("--json", action="store_true", help="print the raw status as JSON")
    p = _cmd(sub, "connect", "drive a pixowl running on another computer (e.g. a Raspberry Pi)",
             "Send display commands to pixowl on another computer instead of this one. Give the link\n"
             "`pixowl web` prints over there (run `pixowl web on` there first). With no LINK, say where\n"
             "commands go. setup, service and web on/off always act on this computer.",
             "  pixowl connect pixowl.local\n"
             "  pixowl connect http://192.168.1.20:7695\n"
             "  pixowl connect --local          back to this computer")
    p.add_argument("link", nargs="?", metavar="LINK", help="the other pixowl's link or name, e.g. pixowl.local")
    p.add_argument("--local", action="store_true", help="forget the other pixowl; use this computer's")
    p = _cmd(sub, "web", "the web app's link; on/off opens it to phones on your Wi-Fi",
             "With no argument, print the web app's link.\n"
             "  on    let phones and other computers on the network open it (restarts the service)\n"
             "  off   only this computer\n"
             "There is no password: while it's on, anyone on your network can change the panel.",
             "  pixowl web\n  pixowl web on")
    p.add_argument("onoff", nargs="?", choices=["on", "off"], metavar="on|off",
                   help="on: open to the network; off: this computer only")

    # -------- showing things
    def text_opts(p):
        p.add_argument("--color", default="ffffff", metavar="HEX", help="text colour as hex, e.g. ff8800")
        p.add_argument("--rainbow", type=int, default=0, choices=range(0, 10), metavar="0-9",
                       help="rainbow colours; 0 = off (use --color), 1-9 = the panel's rainbow styles")
        p.add_argument("--anim", default="scroll_left", choices=ANIMS, metavar="NAME",
                       help="how the text moves: " + ", ".join(ANIMS))
        p.add_argument("--speed", type=int, default=75, choices=range(0, 101), metavar="0-100",
                       help="animation speed, higher is faster")
        p.add_argument("--bg", metavar="HEX", help="background colour as hex (default: black)")

    p = _cmd(sub, "say", "show a message",
             "Show a text message. It stays until you show something else; --for shows it briefly.",
             '  pixowl say "lunch is here"\n'
             '  pixowl say "OPEN" --anim static --color 28e678\n'
             '  pixowl say "party" --rainbow 3 --for 10\n'
             '  pixowl say "HALF OFF RUGS" --fit        sits still: smaller letters, several lines')
    p.add_argument("text", help="the message; quote it if it has spaces")
    text_opts(p)
    p.add_argument("--fit", action="store_true",
                   help="draw it to fit the panel without scrolling (smaller letters or several lines, "
                        "in capitals; scrolls anyway if it can't fit; at most 40 characters). "
                        "Uses --color, or any --rainbow for rainbow letters")
    p.add_argument("--for", dest="secs", type=float, metavar="SECS", help=FOR)

    p = _cmd(sub, "emoji", "show one big emoji",
             "Draw a single emoji with the panel's own font.",
             "  pixowl emoji 🦉\n  pixowl emoji 🎉 --for 6")
    p.add_argument("emoji", help="one emoji character, e.g. 🎉")
    p.add_argument("--for", dest="secs", type=float, metavar="SECS", help=FOR)

    p = _cmd(sub, "show", "show saved things, built-ins or pictures; several take turns",
             "Show one thing, or several taking turns (up to 29; the panel keeps rotating them on its own).\n"
             "THING is something saved (see pixowl list), a built-in (owl, clock, " + ", ".join(effects) + "),\n"
             "or a picture/GIF/folder. Pictures are saved first, so they're in pixowl list and the web\n"
             "app afterwards; the same picture again isn't saved twice. Names: any capitals, and the\n"
             "start of a name is enough if only one thing starts that way.",
             "  pixowl show ~/Pictures/cat.gif\n"
             "  pixowl show logo.png --fit               letterboxed instead of cropped\n"
             "  pixowl show sticker.png --knockout       drop a plain background\n"
             "  pixowl show cat dog fire                 take turns\n"
             "  pixowl show owl --for 10")
    p.add_argument("things", nargs="+", metavar="THING", help="saved names, built-ins, or picture files/folders")
    p.add_argument("--fit", action="store_true", help="pictures: letterbox the whole picture instead of cropping")
    p.add_argument("--knockout", action="store_true", help="pictures: turn a solid background colour black")
    p.add_argument("--for", dest="secs", type=float, metavar="SECS", help=FOR + "; one thing only")

    p = _cmd(sub, "clock", "show a clock",
             "Show a clock. The panel keeps time itself; pixowl sets it on every connect.\n"
             "--style picks the face, and that face is used for every clock from then on\n"
             "(unless you add --for, which just tries it).",
             "  pixowl clock\n  pixowl clock --style 8\n  pixowl clock --style 3 --for 10      try a face\n"
             "  pixowl clock --picture dog            the time beside a saved picture, on a light background")
    p.add_argument("--style", type=_style, metavar="0-8|custom|picture",
                   help="clock face: 0-8 are the panel's built-in faces; custom and picture are pixowl's own")
    p.add_argument("--picture", metavar="NAME", help="use the picture clock with this saved picture")
    p.add_argument("--for", dest="secs", type=float, metavar="SECS", help=FOR)

    _cmd(sub, "auto", "back to normal: add-on screens, then the fallback",
         "Stop showing what you picked. The panel goes back to add-on screens (e.g. Claude sessions)\n"
         "while they're active, then the fallback screen (pixowl idle).", "  pixowl auto")

    # -------- what's saved
    p = _cmd(sub, "add", "save pictures without showing them",
             "Save pictures or GIFs (or every picture in a folder) so you can show them by name,\n"
             "here or in the web app. They're stored as 32x32, ready for the panel.",
             "  pixowl add ~/Pictures/pixel/\n  pixowl add cat.gif --name Biscuit --knockout")
    p.add_argument("files", nargs="+", metavar="FILE", help="pictures, GIFs or folders")
    p.add_argument("--name", help="the name to save it under (one file only; default: the file name)")
    p.add_argument("--fit", action="store_true", help="letterbox the whole picture instead of cropping")
    p.add_argument("--knockout", action="store_true", help="turn a solid background colour black")
    p.add_argument("--grid", action="store_true",
                   help="pixel art drawn on grid paper: read one pixel per square, at its true size")
    _cmd(sub, "list", "everything saved, and the built-ins",
         "List what you can show: saved pictures and messages (newest first), then the built-ins.\n"
         "What's on the panel now is marked with ▶.", "  pixowl list")
    p = _cmd(sub, "remove", "delete saved things",
             "Delete saved pictures or messages by name. Built-ins can't be removed.",
             "  pixowl remove cat\n  pixowl remove cat dog")
    p.add_argument("things", nargs="+", metavar="THING", help="names, as in pixowl list")

    # -------- settings
    p = _cmd(sub, "idle", "what the panel falls back to when add-ons go quiet: owl or clock",
             "Choose the fallback screen and how long to wait for it.\n\n"
             "Add-on screens (e.g. Claude sessions) show while something is happening. When none has\n"
             "had activity for --after minutes, the panel falls back to this screen. With no add-on\n"
             "screens at all, it shows right away. Something you showed overrides both until pixowl auto.\n"
             "With no arguments, print the current choice.",
             "  pixowl idle clock --after 5      the clock, 5 minutes after the last activity\n"
             "  pixowl idle --after 0            fall back as soon as sessions finish\n"
             "  pixowl idle")
    p.add_argument("kind", nargs="?", choices=["owl", "clock"], metavar="KIND", help="the fallback screen: owl or clock")
    p.add_argument("--after", type=float, metavar="MIN",
                   help="minutes without add-on activity before falling back; 0 = right away (default: 10)")
    p = _cmd(sub, "brightness", "0-100, or auto/manual",
             "Set the LED brightness. With no VALUE, print it.\n"
             "auto lets a brightness add-on (e.g. macos_light) follow the room; manual stops that.",
             "  pixowl brightness 40\n  pixowl brightness auto")
    p.add_argument("value", nargs="?", metavar="VALUE", help="0-100, auto or manual")
    _cmd(sub, "on", "turn the LEDs on", "Turn the LEDs back on.", "  pixowl on")
    _cmd(sub, "off", "turn the LEDs off (nothing is lost)",
         "Turn the LEDs off. They stay off (add-ons and the fallback screen won't wake them) until\n"
         "pixowl on, or something you show. Nothing is lost. If the Bluetooth link drops (unplugging\n"
         "turns the panel back on), pixowl forgets off.", "  pixowl off")
    p = _cmd(sub, "preview", "render owl/clock/an effect to a PNG contact sheet",
             "Draw frames to a PNG so you can see them without a panel.\n"
             "WHAT is owl, clock, or an effect: " + ", ".join(effects) + ".",
             "  pixowl preview owl owl.png\n  pixowl preview fire fire.png")
    p.add_argument("what", metavar="WHAT", help="owl, clock, or an effect name")
    p.add_argument("out", metavar="OUT.png", help="where to write the PNG")

    p = _cmd(sub, "service", "run/install/stop the background service on this computer",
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


# ---------------------------------------------------------------- status
def _print_status(st: dict, remote: str = "") -> None:
    pin = st.get("pinned") or {}
    dropped = st.get("link_dropped_at")
    if dropped:
        at = time.strftime("%H:%M", time.localtime(dropped))
        panel = (f"{'reconnected' if st.get('connected') else 'not connected'} — the Bluetooth link dropped "
                 f"at {at}. pixowl hasn't sent anything since. It reconnects when there's something new to show (your next command or an add-on change).")
        showing = (f"unknown since {at}: the last thing sent, or what's saved on the panel "
                   "if it was unplugged")
    else:
        panel = (f"{'connected' if st.get('connected') else 'not connected'}"
                 + (" — the panel answered just now" if st.get("connected") and st.get("link_checked_at")
                    and time.time() - st["link_checked_at"] < 10 else "")
                 + (" (paused)" if st.get("paused") else "")
                 + (" — LEDs off, `pixowl on` to wake" if st.get("power") == "off" else ""))
        showing = st.get('showing') or st.get('screen') or '-'
    lines = [f"pixowl     {remote}"] if remote else []
    lines += [
        f"panel      {panel}",
        f"showing    {showing}" + (" — pixowl auto to go back to normal" if pin.get("kind", "auto") != "auto" else ""),
        f"fallback   {st.get('idle')} after {st.get('idle_after_min', 10):g} min without add-on activity",
        f"brightness {st.get('brightness')} ({st.get('brightness_mode', 'manual')})",
    ]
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
    if e.status == 0 and _remote():
        return f"can't reach the pixowl at {_remote()['url']} — is it on? (pixowl connect --local to use this computer)"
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
    except (ValueError, OSError, RuntimeError) as e:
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
        return _web(cfg, a.onoff)
    if cmd == "connect":
        return _connect(a)
    if getattr(a, "addon_handler", None):
        return a.addon_handler(a, cfg) or 0

    c = _target(cfg)
    if cmd == "status":
        st = c.request("GET", "/v1/status?check=1")
        print(json.dumps(st, indent=2)) if a.json else _print_status(st, _remote().get("url", ""))
        return 0
    if cmd in ("show", "add", "list", "remove"):
        return {"show": _show, "add": _add, "list": _list, "remove": _remove}[cmd](a, c)
    if cmd in ("say", "emoji", "clock"):
        return _say_emoji_clock(a, c)
    if cmd == "auto":
        c.request("PUT", "/v1/mode", {"kind": "auto"})
        print("back to normal")
        return 0
    if cmd == "idle":
        if not a.kind and a.after is None:
            st = c.request("GET", "/v1/status")
            print(f"falls back to {st.get('idle')} after {st.get('idle_after_min', 10):g} min without add-on activity")
            return 0
        body = {"kind": a.kind} if a.kind else {}
        if a.after is not None:
            body["after_min"] = a.after
        c.request("PUT", "/v1/idle", body)
    elif cmd == "brightness":
        if a.value is None:
            st = c.request("GET", "/v1/status")
            print(f"{st.get('brightness')} ({st.get('brightness_mode')})")
            return 0
        if a.value in ("auto", "manual"):
            body = {"mode": a.value}
        elif a.value.isdigit() and int(a.value) <= 100:
            body = {"level": int(a.value)}
        else:
            raise ValueError(f"brightness is 0-100, auto or manual (got {a.value!r})")
        c.request("PUT", "/v1/brightness", body)
    elif cmd in ("on", "off"):
        c.request("PUT", "/v1/power", {"on": cmd == "on"})
    print("ok")
    return 0


# ---------------------------------------------------------------- say / emoji / clock
def _say_emoji_clock(a, c: Client) -> int:
    if a.cmd == "say" and a.fit:
        body = {"op": "message", "text": a.text, "color": "rainbow" if a.rainbow else _hex(a.color), "style": "fit"}
    elif a.cmd == "say":
        body = {"op": "say", "text": a.text, "color": _hex(a.color), "rainbow": a.rainbow, "anim": a.anim,
                "speed": a.speed}
        if a.bg:
            body["bg"] = _hex(a.bg)
    elif a.cmd == "emoji":
        body = {"op": "emoji", "text": a.emoji}
    else:
        body = {"op": "clock"}
        if a.style is not None:
            body["style"] = a.style
        if a.picture:
            if a.secs:
                raise ValueError("--picture sets the clock for good; leave out --for")
            body.update(style="picture", picture=_resolve(_library(c)["items"], a.picture)["id"])
    if a.secs:
        c.request("POST", "/v1/overlay", {**body, "secs": a.secs})
        print("ok")
        return 0
    kind = body.pop("op")
    r = c.request("PUT", "/v1/mode", {"kind": kind, **body}, timeout=180)
    print("showing — pixowl auto goes back to normal"
          + ("" if r.get("applied", True) else " (saved; the panel isn't reachable right now)"))
    return 0


# ---------------------------------------------------------------- the library
def _library(c: Client) -> dict:
    return c.request("GET", "/v1/library")


def _find(items: list[dict], name: str) -> list[dict]:
    """Saved things called NAME (any capitals), else the ones whose name starts with it."""
    n = name.strip().casefold()
    exact = [i for i in items if i["name"].casefold() == n or i["id"] == name]
    if exact:
        return exact
    return [i for i in items if i["name"].casefold().startswith(n)]


def _resolve(items: list[dict], name: str) -> dict:
    found = _find(items, name)
    if not found:
        raise ValueError(f"nothing saved called {name!r} — see pixowl list")
    if len(found) > 1 and len({i["name"].casefold() for i in found}) > 1:
        raise ValueError(f"{name!r} could be {', '.join(i['name'] for i in found[:6])}; give more of the name")
    return found[0]                              # same name saved twice: the newest


def _upload(c: Client, path: Path, name: str | None, fit: bool, knockout: bool, grid: bool = False) -> dict:
    from pixowl.library import strip_from_file
    png, delays = strip_from_file(path, fit=fit, knockout=knockout, grid=grid)
    return c.request("POST", "/v1/library/pictures", timeout=120,
                     body={"name": name or path.stem, "strip_png_b64": base64.b64encode(png).decode(),
                           "delays": delays})["item"]


def _is_file_arg(arg: str) -> bool:
    p = Path(arg).expanduser()
    return p.is_dir() or (p.is_file() and p.suffix.lower() in IMAGE_EXTS)


def _looks_like_a_file(arg: str) -> bool:
    return "/" in arg or arg.startswith("~") or Path(arg).suffix.lower() in IMAGE_EXTS or Path(arg).expanduser().exists()


def _add(a, c: Client) -> int:
    for arg in a.files:
        p = Path(arg).expanduser()
        if not p.exists():
            raise ValueError(f"no picture at {arg}")
        if p.is_file() and p.suffix.lower() not in IMAGE_EXTS:
            raise ValueError(f"{arg} isn't a picture pixowl can read (pictures end in {', '.join(IMAGE_EXTS)})")
    files = [f for arg in a.files for f in _files(arg)]
    if not files:
        raise ValueError("no pictures found there")
    if a.name and len(files) > 1:
        raise ValueError("--name works with one file at a time")
    for f in files:
        print(f"saved {_upload(c, f, a.name, a.fit, a.knockout, a.grid)['name']}")
    return 0


def _show(a, c: Client) -> int:
    items = _library(c)["items"]
    ids: list[str] = []
    for arg in a.things:
        if _is_file_arg(arg):
            for f in _files(arg):
                item = _upload(c, f, None, a.fit, a.knockout)
                ids.append(item["id"])
        elif not _find(items, arg) and _looks_like_a_file(arg):
            raise ValueError(f"no picture at {arg} (pictures end in {', '.join(IMAGE_EXTS)})")
        else:
            ids.append(_resolve(items, arg)["id"])
    ids = list(dict.fromkeys(ids))
    if not ids:
        raise ValueError("nothing to show")
    if a.secs:
        if len(ids) > 1:
            raise ValueError("--for shows one thing; leave it out to have several take turns")
        c.request("POST", "/v1/overlay", {"op": "item", "id": ids[0], "secs": a.secs})
        print("ok")
        return 0
    c.request("PUT", "/v1/showing", {"items": ids})
    return _wait_showing(c, ids)


def _wait_showing(c: Client, ids: list[str], limit: float = 600) -> int:
    """The service puts a pick up in the background; wait until the panel has it, saying how it goes."""
    tty = sys.stdout.isatty()
    start = time.monotonic()
    shown = ""
    while time.monotonic() - start < limit:
        v = _library(c)
        if v.get("showing") == ids:
            if tty and shown:
                print("\r" + " " * len(shown) + "\r", end="")
            print("showing — pixowl auto goes back to normal")
            return 0
        if not v.get("connected") and time.monotonic() - start > 20:
            print("saved; it will show when the panel is reachable")
            return 0
        s = (v.get("pending") or {}).get("sending") or v.get("sending")
        if s and tty:
            line = (f"getting it ready… {s['done']} of {s['total']} sent"
                    + (f", about {s['eta_s']} s left" if s.get("eta_s") is not None else ""))
            print("\r" + line.ljust(len(shown)), end="", flush=True)
            shown = line
        _sleep(0.5)
    print("\nstill sending; check pixowl status")
    return 0


def _list(a, c: Client) -> int:
    v = _library(c)
    showing = set(v.get("showing") or [])
    user = [i for i in v["items"] if not i["builtin"]]
    built = [i for i in v["items"] if i["builtin"]]

    def mark(i):
        return "▶ " if i["id"] in showing else "  "
    if user:
        print("saved")
        for i in user:
            print(f"{mark(i)}{i['name']}" + ("  (message)" if i.get("kind") == "message" else ""))
    else:
        print("nothing saved yet — pixowl add FILES, or pixowl show FILE")
    print("built in")
    print("  " + "  ".join(("▶ " if i["id"] in showing else "") + i["name"].lower() for i in built))
    return 0


def _remove(a, c: Client) -> int:
    items = [i for i in _library(c)["items"]]
    for name in a.things:
        found = _find(items, name)
        user = [i for i in found if not i["builtin"]]
        if not found:
            raise ValueError(f"nothing saved called {name!r} — see pixowl list")
        if not user:
            raise ValueError(f"{found[0]['name']} is built in and can't be removed")
        if len(user) > 1:
            raise ValueError(f"{name!r} matches {len(user)} saved things ({', '.join(i['name'] for i in user[:6])}); "
                             "give the whole name")
        c.request("DELETE", f"/v1/library/{user[0]['id']}")
        items = [i for i in items if i["id"] != user[0]["id"]]
        print(f"removed {user[0]['name']}")
    return 0


# ---------------------------------------------------------------- connect / web
def _connect(a) -> int:
    if a.local:
        _remote_path().unlink(missing_ok=True)
        print("commands go to this computer's pixowl")
        return 0
    if not a.link:
        r = _remote()
        print(f"commands go to {r['url']}" if r else "commands go to this computer's pixowl")
        return 0
    url = parse_link(a.link)
    try:
        st = Client(url).request("GET", "/v1/status", timeout=8)
    except PixowlError as e:
        if e.status == 0:
            raise ValueError(f"nothing answers at {url} — is that computer on, and did you run "
                             "`pixowl web on` there?") from None
        if e.status in (401, 403):
            raise ValueError(f"{url} turned this computer away: run `pixowl web on` there "
                             "(and update it, if it still asks for a key)") from None
        raise
    p = _remote_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"url": url}))
    print(f"connected to {url} — its panel is {'connected' if st.get('connected') else 'not connected'}")
    print("display commands go there now; pixowl connect --local to switch back")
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


def _start_service(cfg: dict) -> None:
    from pixowl import servicemgr
    servicemgr.start(_client(cfg))


def _stop_service(c: Client) -> None:
    if c.reachable():
        c.request("POST", "/v1/service/stop")
        for _ in range(50):                   # don't return while the old one still answers
            if not c.reachable():
                break
            _sleep(0.2)


def _web(cfg, onoff: str | None) -> int:
    if onoff:
        _stop_service(_client(cfg))            # first, or it would save its old config over ours
        cfg = cfgmod.load_config()
        if onoff == "on":
            cfg["api"]["host"] = "0.0.0.0"
        else:
            cfg["api"]["host"] = "127.0.0.1"
        cfgmod.save_config(cfg)
        _start_service(cfg)
    api_cfg = cfg["api"]
    host, port = str(api_cfg.get("host", "127.0.0.1")), int(api_cfg.get("port", DEFAULT_PORT))
    at = "" if port == 80 else f":{port}"
    if host in ("127.0.0.1", "localhost", "::1"):
        print(f"http://127.0.0.1{at}/")
        print("Only this computer can open it. pixowl web on opens it to phones on your Wi-Fi.")
        return 0
    names = [host] if host not in ("0.0.0.0", "::") else _lan_names()
    for n in names:
        print(f"http://{n}{at}/")
    print("Anyone on your network can open it and change the panel. pixowl web off closes it.")
    return 0


# ---------------------------------------------------------------- local-only commands
def _preview(what: str, out: str) -> int:
    from pixowl.render import clockface, effects, owl, preview
    if what == "owl":
        frames, _ = owl.owl_frames()
        preview.contact_sheet(frames, out, every=1)
    elif what == "clock":
        preview.contact_sheet([clockface.clock_frame(time.time())], out, every=1)
    elif what in effects.EFFECTS:
        preview.contact_sheet(effects.effect_frames(what)[0], out)
    else:
        raise ValueError(f"preview what? owl, clock or one of: {', '.join(effects.EFFECTS)}")
    print(out)
    return 0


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
        _stop_service(c)
        print("stopped")
        return 0
    c.ensure_service()
    c.request("POST", f"/v1/service/{action}")
    print("paused — Bluetooth released" if action == "pause" else "resumed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
