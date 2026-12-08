"""`pixowl claude ...` subcommands (registered through the pixowl.cli entry point)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def register_cli(sub) -> None:
    p = sub.add_parser("claude", help="show your Claude Code sessions on the panel (and list them)",
                       description="Show Claude Code sessions on the panel.\n\n"
                       "  (nothing)  show them: start the service if needed, unpin (back to auto)\n"
                       "             and list each session and what the panel shows for it\n"
                       "  status     list the sessions without changing what's on the panel\n"
                       "  hide WHO   take a session off the panel (by colour or name) until it does\n"
                       "             something new or needs you\n"
                       "  install    add the hooks and the /pixowl skill to Claude Code\n"
                       "  uninstall  remove them\n"
                       "  status     are they installed?\n"
                       "  migrate    import settings from the old claude_pixel setup",
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", nargs="?", choices=["install", "uninstall", "status", "hide", "migrate"],
                   metavar="ACTION", help="status, hide, install, uninstall or migrate; leave out to show your sessions")
    p.add_argument("who", nargs="*", help="hide: the sessions' colours or names")
    p.add_argument("--from", dest="src", default=str(Path.home() / ".claude" / "pixel" / "config.json"),
                   help="migrate: the old claude_pixel config.json")
    p.add_argument("--dry-run", action="store_true", help="migrate: show what would change without saving")
    p.set_defaults(addon_handler=handle)


def handle(a, cfg) -> int:
    from pixowl_claude import install
    if a.action == "install":
        install.install()
        print("Claude Code hooks and the pixowl skill are installed. New sessions will show on the panel.")
    elif a.action == "uninstall":
        install.uninstall()
        print("removed the Claude Code hooks and skill")
    elif a.action in (None, "status"):
        return _show(a.action is None, cfg)
    elif a.action == "hide":
        return _hide(a.who, cfg)
    else:
        from pixowl_claude.migrate import migrate
        print(json.dumps(migrate(Path(a.src).expanduser(), dry_run=a.dry_run), indent=2))
    return 0


def _show(unpin: bool, cfg) -> int:
    from pixowl.cli import _client
    from pixowl_claude import install
    c = _client(cfg)
    c.ensure_service()                          # starts the service if it isn't running
    if unpin:
        c.request("PUT", "/v1/mode", {"kind": "auto"})
    st = c.request("GET", "/v1/status")
    if not install.is_installed():
        print("the Claude Code hooks aren't installed, so no sessions will show: pixowl claude install")
    sessions = ((st.get("addon_info") or {}).get("claude") or {}).get("sessions") or []
    if unpin:
        print("showing Claude sessions (unpinned, back to auto)")
    else:
        pin = (st.get("pinned") or {}).get("kind", "auto")
        print(f"on the panel: {st.get('showing') or '-'}"
              + (f" — {pin} is pinned; pixowl claude to show sessions" if pin != "auto" else ""))
    if not sessions:
        print("no open Claude Code sessions")
    rows = [("NAME", "PROJECT", "STATE", "COLOUR")] + [
        (s.get("name") or "-", s["project"] + (" (background)" if s.get("kind") == "background" else ""),
         s["state"] + (f" ({s['tool']})" if s.get("tool") else ""),
         s.get("color") or "") for s in sessions]
    widths = [max(len(r[i]) for r in rows) for i in range(3)]
    if sessions:
        for r in rows:
            print("  " + "  ".join(f"{r[i]:<{widths[i]}}" for i in range(3)) + f"  {r[3]}".rstrip())
    return 0


def _hide(who: list[str], cfg) -> int:
    import sys
    from pixowl.cli import _client
    from pixowl_claude import hook, sessions
    if not who:
        print("pixowl claude hide: say which session, by colour or name (see pixowl claude status)", file=sys.stderr)
        return 1
    c = _client(cfg)
    c.ensure_service()
    open_ = ((c.request("GET", "/v1/status").get("addon_info") or {}).get("claude") or {}).get("sessions") or []
    for w in who:
        match = [s for s in open_ if w.lower() in ((s.get("color") or "").lower(), (s.get("name") or "").lower())]
        if not match:
            have = ", ".join(f"{s.get('color')}" + (f" ({s['name']})" if s.get("name") else "") for s in open_)
            print(f"pixowl claude hide: no session called {w!r}; showing: {have or 'none'}", file=sys.stderr)
            return 1
        for s in match:
            sessions.hide(hook.addon_dir(), s["id"])
            print(f"hid {s.get('color')} ({s.get('name') or s['project']}) until it does something new")
    return 0
