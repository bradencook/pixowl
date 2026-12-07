"""One-time move from the old claude_pixel setup (~/.claude/pixel/config.json) to pixowl.
Lives in the Claude add-on because only that setup ever had this file."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from pixowl import config as cfgmod
from pixowl import paths

# legacy key → (section, key) in the pixowl config
FIELDS = {
    "address": ("device", "address"),
    "brightness": ("display", "brightness"),
    "brightness_mode": ("display", "brightness_mode"),
    "clock_style": ("display", "clock_style"),
    "clock_show_date": ("display", "clock_show_date"),
    "clock_24h": ("display", "clock_24h"),
    "idle_mode": ("display", "idle"),
    "clock_after_idle_min": ("display", "idle_after_min"),
    "gallery_max_kb": ("gallery", "max_kb"),
}
ADDON_FIELDS = {
    "brightness_anchors": ("macos_light", "brightness_anchors"),
    "brightness_schedule": ("macos_light", "brightness_schedule"),
    "terminal_tint": ("claude", "terminal_tint"),
    "terminal_bg": ("claude", "terminal_bg"),
    "tint_strength": ("claude", "tint_strength"),
    "keep_awake_while_working": ("claude", "keep_awake"),
}
STATE_FIELDS = ("gallery_sig", "gallery_slots", "gallery_count")


def _copy_pinned(pinned: dict, dry_run: bool) -> dict:
    kind = pinned.get("kind", "auto")
    if kind == "status":
        return {"kind": "auto"}
    out = {k: v for k, v in pinned.items() if k not in ("sig", "source")}
    dest = paths.pinned_dir() / f"migrated-{kind}"

    def move(p: str) -> str | None:
        src = Path(p)
        if not src.exists():
            return None
        dst = dest / src.name
        if not dry_run:
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        return str(dst)

    if "items" in out:
        out["items"] = [d for d in (move(p) for p in out["items"]) if d]
    if "path" in out:
        out["path"] = move(out["path"])
        if out["path"] is None:
            return {"kind": "auto"}
    return out


def migrate(legacy_path: Path, dry_run: bool = False) -> dict:
    """Map the legacy config into pixowl's config + state. Returns what was (or would be) written."""
    old = json.loads(Path(legacy_path).read_text())
    cfg = cfgmod.load_config()
    if "_error" in cfg:
        raise ValueError(f"fix {paths.config_path()} first: {cfg['_error']}")
    summary: dict = {}
    for k, (section, key) in FIELDS.items():
        if k in old:
            cfg.setdefault(section, {})[key] = old[k]
            summary.setdefault(section, {})[key] = old[k]
    for k, (addon, key) in ADDON_FIELDS.items():
        if k in old:
            cfg["addons"].setdefault(addon, {})[key] = old[k]
            summary.setdefault("addons", {}).setdefault(addon, {})[key] = old[k]
    if "pinned" in old:
        cfg["pinned"] = summary["pinned"] = _copy_pinned(old["pinned"] or {}, dry_run)
    state = cfgmod.load_state()
    moved = {k: old[k] for k in STATE_FIELDS if k in old}
    state.update(moved)
    summary["state"] = moved
    if not dry_run:
        cfgmod.save_config(cfg)
        cfgmod.save_state(state)
    return summary
