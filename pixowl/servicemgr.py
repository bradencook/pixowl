"""Run the pixowl service at login: a launchd agent on macOS, a systemd user unit on Linux.
(systemd approach credited to ipixel-bridge in CREDITS.md.)"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from xml.sax.saxutils import escape

from pixowl import paths

LABEL = "dev.pixowl.service"


def launchd_plist(python: str) -> str:
    log = escape(str(paths.log_path()))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
\t<key>Label</key>
\t<string>{LABEL}</string>
\t<key>ProgramArguments</key>
\t<array>
\t\t<string>{escape(python)}</string>
\t\t<string>-m</string>
\t\t<string>pixowl</string>
\t\t<string>service</string>
\t\t<string>run</string>
\t</array>
\t<key>RunAtLoad</key>
\t<true/>
\t<key>KeepAlive</key>
\t<dict>
\t\t<key>SuccessfulExit</key>
\t\t<false/>
\t</dict>
\t<key>StandardOutPath</key>
\t<string>{log}</string>
\t<key>StandardErrorPath</key>
\t<string>{log}</string>
</dict>
</plist>
"""


def systemd_unit(python: str) -> str:
    return f"""[Unit]
Description=pixowl LED panel service
After=bluetooth.target network-online.target

[Service]
ExecStart={python} -m pixowl service run
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
"""


def _plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def _unit_path() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "systemd" / "user" / "pixowl.service"


def is_installed() -> bool:
    return (_plist_path() if sys.platform == "darwin" else _unit_path()).exists()


def install() -> None:
    paths.ensure_dirs()
    if sys.platform == "darwin":
        p = _plist_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(launchd_plist(sys.executable))
        uid = os.getuid()
        subprocess.run(["launchctl", "bootout", f"gui/{uid}", str(p)], capture_output=True)
        subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(p)], check=True)
    elif sys.platform.startswith("linux"):
        p = _unit_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(systemd_unit(sys.executable))
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
        subprocess.run(["systemctl", "--user", "enable", "--now", "pixowl.service"], check=True)
    else:
        raise ValueError("starting at login is supported on macOS and Linux only")


def uninstall() -> None:
    if sys.platform == "darwin":
        p = _plist_path()
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}", str(p)], capture_output=True)
        p.unlink(missing_ok=True)
    elif sys.platform.startswith("linux"):
        subprocess.run(["systemctl", "--user", "disable", "--now", "pixowl.service"], capture_output=True)
        _unit_path().unlink(missing_ok=True)
        subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)


def start(client, timeout: float = 15) -> None:
    """Start the service the way it normally runs: through launchd/systemd when installed (so it
    stays managed), else in the background."""
    if not is_installed():
        client.ensure_service(timeout=timeout)
        return
    if sys.platform == "darwin":
        subprocess.run(["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{LABEL}"], check=True)
    else:
        subprocess.run(["systemctl", "--user", "restart", "pixowl.service"], check=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if client.reachable():
            return
        time.sleep(0.2)
    raise RuntimeError("the pixowl service didn't come back — see `pixowl service logs`")


def logs(n: int = 50) -> str:
    try:
        return "\n".join(paths.log_path().read_text(errors="replace").splitlines()[-n:])
    except FileNotFoundError:
        return "(no log yet)"
