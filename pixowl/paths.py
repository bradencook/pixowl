"""Where pixowl keeps its config and state. Stdlib only, no side effects (hooks import this).

macOS/Linux: XDG layout (~/.config/pixowl, ~/.local/state/pixowl), honouring XDG_* overrides.
Windows (not supported yet, but not blocked): %APPDATA%\\pixowl and %LOCALAPPDATA%\\pixowl.
"""
import os
import sys
from pathlib import Path

APP = "pixowl"


def _base(xdg_var: str, default: str, win_var: str) -> Path:
    if os.environ.get(xdg_var):
        return Path(os.environ[xdg_var])
    if sys.platform == "win32" and os.environ.get(win_var):
        return Path(os.environ[win_var])
    return Path.home() / default


def config_dir() -> Path:
    return _base("XDG_CONFIG_HOME", ".config", "APPDATA") / APP


def state_dir() -> Path:
    return _base("XDG_STATE_HOME", os.path.join(".local", "state"), "LOCALAPPDATA") / APP


def config_path() -> Path:
    return config_dir() / "config.toml"


def state_path() -> Path:
    return state_dir() / "state.json"


def status_path() -> Path:
    return state_dir() / "status.json"


def log_path() -> Path:
    return state_dir() / "service.log"


def lock_path() -> Path:
    return state_dir() / "service.lock"


def pinned_dir() -> Path:
    return state_dir() / "pinned"


def ensure_dirs() -> None:
    for d in (config_dir(), state_dir(), pinned_dir()):
        d.mkdir(parents=True, exist_ok=True)
