"""User config (TOML, hand-editable) and service state (JSON, machine-owned)."""
import copy
import json
import os
import tomllib
from pathlib import Path

import tomli_w

from pixowl import paths

DEFAULTS: dict = {
    "device": {"address": "", "name": ""},
    "api": {"host": "127.0.0.1", "port": 7695},
    "display": {
        "brightness": 20,
        "brightness_mode": "manual",
        "idle": "owl",
        "idle_after_min": 10,
        "clock_style": 1,
        "clock_picture": "",
        "clock_show_date": True,
        "clock_24h": False,
    },
    "gallery": {"max_kb": 300, "keep_on_panel": True},
    "service": {"exit_after_idle_min": 0},
    "pinned": {"kind": "auto"},
    "addons": {},
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def load_config(path: Path | None = None) -> dict:
    path = path or paths.config_path()
    try:
        user = tomllib.loads(path.read_text())
    except FileNotFoundError:
        return copy.deepcopy(DEFAULTS)
    except (tomllib.TOMLDecodeError, OSError, UnicodeDecodeError) as e:
        cfg = copy.deepcopy(DEFAULTS)
        cfg["_error"] = f"{path}: {e}"
        return cfg
    cfg = _merge(DEFAULTS, user)
    cfg["api"].pop("token", None)        # older pixowl had an API key; there is none now
    return cfg


def _public(d):
    if isinstance(d, dict):
        return {k: _public(v) for k, v in d.items() if not str(k).startswith("_") and v is not None}
    return d


def save_config(cfg: dict, path: Path | None = None) -> None:
    """Write the config. Refuses while the file on disk is broken: `cfg` is then only defaults,
    and writing it would silently wipe the user's settings (address, brightness, ...)."""
    if cfg.get("_error"):
        raise ValueError(f"config.toml has an error; fix it first (nothing was saved): {cfg['_error']}")
    _atomic_write(path or paths.config_path(), tomli_w.dumps(_public(cfg)).encode())


def load_state() -> dict:
    try:
        return json.loads(paths.state_path().read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    _atomic_write(paths.state_path(), json.dumps(state, indent=2).encode())
