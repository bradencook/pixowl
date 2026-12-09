"""What is Spotify playing? Asks the Spotify desktop app over AppleScript (macOS only).

The script checks `is running` first so polling never launches Spotify. The first call
makes macOS ask once for permission to control Spotify. Another source (the Spotify Web
API, for a panel with no Mac nearby) would only need to return the same `Track`.
"""
from __future__ import annotations

import subprocess
from typing import NamedTuple


class Track(NamedTuple):
    id: str
    artwork_url: str
    name: str
    artist: str


SCRIPT = '''
if application "Spotify" is running then
    tell application "Spotify"
        if player state is playing then
            set t to current track
            return (id of t) & tab & (artwork url of t) & tab & (name of t) & tab & (artist of t)
        end if
    end tell
end if
return ""
'''


def parse(out: str) -> Track | None:
    parts = out.strip("\n").split("\t")
    if len(parts) != 4 or not parts[0]:
        return None
    return Track(*parts)


def now_playing() -> Track | None:
    """The playing track, or None when Spotify is paused, closed, or not reachable."""
    try:
        r = subprocess.run(["osascript", "-e", SCRIPT], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return parse(r.stdout) if r.returncode == 0 else None
