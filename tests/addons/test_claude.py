import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("pixowl_claude")
from pixowl_claude import hook, install                      # noqa: E402
from pixowl_claude.addon import ClaudeAddon                   # noqa: E402

from pixowl import addons, config, paths                     # noqa: E402
from pixowl.device import FakeDevice                         # noqa: E402
from pixowl.service import Service                           # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def ev(name, sid="s1", **kw):
    return {"hook_event_name": name, "session_id": sid, "cwd": "/proj", **kw}


def sess(sid="s1"):
    return json.loads((paths.state_dir() / "claude" / "sessions" / f"{sid}.json").read_text())


def test_hook_prompt_sets_thinking(tmp_home):
    hook.handle(ev("UserPromptSubmit"), now=100.0)
    s = sess()
    assert s["state"] == "thinking" and s["turn_start"] == 100.0 and s["auto_color"] == "cyan"


def test_hook_permission_notification_sets_attention(tmp_home):
    hook.handle(ev("UserPromptSubmit"), now=100.0)
    hook.handle(ev("Notification", notification_type="permission_prompt"), now=101.0)
    assert sess()["state"] == "attention"


def test_hook_stop_sets_done_with_turn_secs(tmp_home):
    hook.handle(ev("UserPromptSubmit"), now=100.0)
    hook.handle(ev("Stop"), now=142.0)
    s = sess()
    assert s["state"] == "done" and s["turn_secs"] == 42.0


def test_hook_session_end_removes_file(tmp_home):
    hook.handle(ev("SessionStart"), now=100.0)
    hook.handle(ev("SessionEnd"), now=101.0)
    assert not (paths.state_dir() / "claude" / "sessions" / "s1.json").exists()


def test_hook_second_session_gets_different_color(tmp_home):
    hook.handle(ev("SessionStart", sid="a"), now=1.0)
    hook.handle(ev("SessionStart", sid="b"), now=2.0)
    assert sess("a")["auto_color"] != sess("b")["auto_color"]


def test_hook_under_150ms(tmp_home):
    env = dict(os.environ, PIXOWL_HOOK_NO_SPAWN="1")
    payload = json.dumps(ev("PreToolUse", tool_name="Read"))
    times = []
    for _ in range(5):
        t = time.perf_counter()
        r = subprocess.run([sys.executable, "-m", "pixowl_claude.hook"], input=payload, text=True, env=env,
                           capture_output=True)
        times.append(time.perf_counter() - t)
        assert r.returncode == 0
    assert statistics.median(times) < 0.15


async def test_addon_attention_layer(tmp_home):
    hook.handle(ev("UserPromptSubmit"), now=time.time())
    hook.handle(ev("PermissionRequest"), now=time.time())
    p = paths.state_dir() / "claude" / "sessions" / "s1.json"
    s = json.loads(p.read_text()); s["pid"] = os.getpid(); p.write_text(json.dumps(s))
    a = ClaudeAddon()
    svc = Service(config.load_config(), {}, FakeDevice(), addons=[a])
    await addons.start_addons(svc)
    await a.tick(time.time())
    layer = svc.layers["claude"]
    assert layer.attention and layer.active and layer.gif.startswith(b"GIF")


async def test_addon_no_sessions_no_layer(tmp_home):
    a = ClaudeAddon()
    svc = Service(config.load_config(), {}, FakeDevice(), addons=[a])
    await addons.start_addons(svc)
    await a.tick(time.time())
    assert "claude" not in svc.layers


def test_install_preserves_other_hooks(tmp_path, tmp_home):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"model": "x", "hooks": {
        "Stop": [{"hooks": [{"type": "command", "command": "afplay /System/Library/Sounds/Pop.aiff"}]},
                 {"hooks": [{"type": "command", "command": '"/x/.venv/bin/python3" "/x/claude_pixel/hook.py"'}]}],
    }}))
    install.install(settings, skills_dir=tmp_path / "skills")
    data = json.loads(settings.read_text())
    stop = json.dumps(data["hooks"]["Stop"])
    assert "afplay" in stop and "claude_pixel" not in stop and "pixowl_claude.hook" in stop
    assert set(install.EVENTS) <= set(data["hooks"])
    assert data["model"] == "x"
    assert (tmp_path / "settings.json.bak-pixowl").exists()
    assert (tmp_path / "skills" / "pixowl" / "SKILL.md").exists()
    install.install(settings, skills_dir=tmp_path / "skills")          # idempotent
    assert json.dumps(json.loads(settings.read_text())["hooks"]["Stop"]).count("pixowl_claude.hook") == 1
    install.uninstall(settings, skills_dir=tmp_path / "skills")
    assert "pixowl_claude" not in settings.read_text() and "afplay" in settings.read_text()


def test_core_does_not_import_claude():
    for f in (ROOT / "pixowl").rglob("*.py"):
        assert not re.search(r"pixowl_claude|\.claude\b|~/.claude", f.read_text()), f


def test_install_replaces_hooks_and_skill_from_the_old_glowl_name(tmp_path, tmp_home):
    settings = tmp_path / "settings.json"
    old = '"/x/.venv/bin/python3" -m ' + "gl" + "owl_claude.hook"
    settings.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": old}]}]}}))
    (tmp_path / "skills" / ("gl" + "owl")).mkdir(parents=True)
    install.install(settings, skills_dir=tmp_path / "skills")
    stop = json.dumps(json.loads(settings.read_text())["hooks"]["Stop"])
    assert ("gl" + "owl_claude") not in stop and stop.count("pixowl_claude.hook") == 1
    assert not (tmp_path / "skills" / ("gl" + "owl")).exists()
