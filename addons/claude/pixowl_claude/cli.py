"""`pixowl claude ...` subcommands (registered through the pixowl.cli entry point)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def register_cli(sub) -> None:
    p = sub.add_parser("claude", help="Claude Code status add-on: install, uninstall, status, migrate",
                       description="Show Claude Code sessions on the panel.\n\n"
                       "  install    add the hooks and the /pixowl skill to Claude Code\n"
                       "  uninstall  remove them\n"
                       "  status     are they installed?\n"
                       "  migrate    import settings from the old claude_pixel setup",
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["install", "uninstall", "status", "migrate"], metavar="ACTION",
                   help="install, uninstall, status or migrate")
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
    elif a.action == "status":
        print(f"hooks installed: {install.is_installed()}")
    else:
        from pixowl_claude.migrate import migrate
        print(json.dumps(migrate(Path(a.src).expanduser(), dry_run=a.dry_run), indent=2))
    return 0
