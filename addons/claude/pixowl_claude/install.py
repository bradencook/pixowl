"""Wire the hook into Claude Code (~/.claude/settings.json) and install the skill.
Merges: every other hook is kept; old claude_pixel hooks are replaced; a backup is written once."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

EVENTS = ["SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "PermissionRequest",
          "Notification", "Stop", "StopFailure", "SessionEnd"]
MARKERS = ("pixowl_claude.hook", "glowl_claude.hook", "claude_pixel/hook.py")  # current + names this project had before
OLD_SKILL = "glowl"  # this add-on's skill folder under the project's earlier name
SKILL_SRC = Path(__file__).parent / "skill" / "SKILL.md"


def _settings_path() -> Path:
    return Path.home() / ".claude" / "settings.json"


def _skills_dir() -> Path:
    return Path.home() / ".claude" / "skills"


def _strip(hooks: dict) -> dict:
    out = {}
    for event, groups in hooks.items():
        kept = []
        for g in groups:
            hs = [h for h in g.get("hooks", []) if not any(m in str(h.get("command", "")) for m in MARKERS)]
            if hs:
                kept.append({**g, "hooks": hs})
        if kept:
            out[event] = kept
    return out


def _load(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def install(settings_path: Path | None = None, skills_dir: Path | None = None) -> None:
    path = settings_path or _settings_path()
    data = _load(path)
    backup = path.with_name(path.name + ".bak-pixowl")
    if path.exists() and not backup.exists():
        shutil.copy2(path, backup)
    hooks = _strip(data.get("hooks", {}))
    cmd = f'"{sys.executable}" -m pixowl_claude.hook'
    for event in EVENTS:
        hooks.setdefault(event, []).append({"hooks": [{"type": "command", "command": cmd, "timeout": 5}]})
    data["hooks"] = hooks
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n")
    shutil.rmtree((skills_dir or _skills_dir()) / OLD_SKILL, ignore_errors=True)
    dst = (skills_dir or _skills_dir()) / "pixowl"
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SKILL_SRC, dst / "SKILL.md")


def uninstall(settings_path: Path | None = None, skills_dir: Path | None = None) -> None:
    path = settings_path or _settings_path()
    data = _load(path)
    if "hooks" in data:
        data["hooks"] = _strip(data["hooks"])
        path.write_text(json.dumps(data, indent=2) + "\n")
    shutil.rmtree((skills_dir or _skills_dir()) / "pixowl", ignore_errors=True)


def is_installed(settings_path: Path | None = None) -> bool:
    return "pixowl_claude.hook" in json.dumps(_load(settings_path or _settings_path()).get("hooks", {}))
