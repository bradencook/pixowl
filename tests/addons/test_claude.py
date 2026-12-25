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
from pixowl_claude import hook, install, tiles               # noqa: E402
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


@pytest.mark.parametrize("w,h", [(10, 16), (10, 15), (15, 16), (15, 15), (10, 10)])
def test_attention_tile_bang_is_crisp_and_centred(w, h):
    """The ! in a grid tile: a straight bar and a separate dot, centred, no smudges."""
    frame = tiles.tile_frames({"state": "attention", "id": "a", "cwd": "/x"}, w, h)[4]
    inner = [(x, y) for y in range(1, h - 1) for x in range(1, w - 1) if sum(frame.getpixel((x, y))) > 40]
    xs = sorted({x for x, _ in inner})
    assert xs and xs[0] + xs[-1] == w - 1, f"not centred: columns {xs}"
    rows = sorted({y for _, y in inner})
    gaps = [b for a, b in zip(rows, rows[1:]) if b - a > 1]
    assert len(gaps) == 1, f"expected bar, gap, dot; lit rows {rows}"
    lit = {frame.getpixel(p) for p in inner}
    assert len(lit) == 1, "one solid colour: no glow halo"


async def test_addon_reports_its_sessions_in_service_status(tmp_home):
    hook.handle(ev("UserPromptSubmit", cwd="/code/shop"), now=time.time())
    hook.handle(ev("PreToolUse", cwd="/code/shop", tool_name="Bash"), now=time.time())
    p = paths.state_dir() / "claude" / "sessions" / "s1.json"
    s = json.loads(p.read_text()); s["pid"] = os.getpid(); p.write_text(json.dumps(s))
    a = ClaudeAddon()
    svc = Service(config.load_config(), {}, FakeDevice(), addons=[a])
    await addons.start_addons(svc)
    await a.tick(time.time())
    info = svc.status()["addon_info"]["claude"]
    assert info["sessions"] == [{"id": "s1", "kind": "session", "project": "shop", "name": None,
                                 "state": "working", "tool": "Bash", "color": info["sessions"][0]["color"]}]


def _cli_status(monkeypatch, status):
    from pixowl.client import Client
    sent = []
    monkeypatch.setattr(Client, "ensure_service", lambda self, timeout=5: sent.append("ensure"))
    monkeypatch.setattr(Client, "request", lambda self, m, path, body=None, timeout=20:
                        sent.append((m, path, body)) or status)
    return sent


ST = {"pinned": {"kind": "auto"}, "showing": "claude (add-on screen)", "addon_info": {"claude": {"sessions": [
    {"project": "shop", "state": "needs you", "tool": None, "color": "red"},
    {"project": "pixowl", "state": "working", "tool": "Edit", "color": None}]}}}


def test_pixowl_claude_alone_shows_the_sessions_and_unpins(tmp_home, monkeypatch, capsys):
    from pixowl import cli
    monkeypatch.setattr(install, "is_installed", lambda: True)
    sent = _cli_status(monkeypatch, ST)
    assert cli.main(["claude"]) == 0
    assert "ensure" in sent and ("PUT", "/v1/mode", {"kind": "auto"}) in sent
    out = capsys.readouterr().out
    assert "shop" in out and "needs you" in out and "pixowl" in out and "working (Edit)" in out


def test_pixowl_claude_status_lists_without_unpinning(tmp_home, monkeypatch, capsys):
    from pixowl import cli
    monkeypatch.setattr(install, "is_installed", lambda: True)
    sent = _cli_status(monkeypatch, ST)
    assert cli.main(["claude", "status"]) == 0
    assert not [c for c in sent if c != "ensure" and c[0] == "PUT"]
    assert "needs you" in capsys.readouterr().out


def test_pixowl_claude_says_when_hooks_are_missing(tmp_home, monkeypatch, capsys):
    from pixowl import cli
    monkeypatch.setattr(install, "is_installed", lambda: False)
    _cli_status(monkeypatch, {**ST, "addon_info": {"claude": {"sessions": []}}})
    cli.main(["claude", "status"])
    assert "pixowl claude install" in capsys.readouterr().out


def test_sessions_pick_up_the_name_from_rename(tmp_home, tmp_path):
    from pixowl_claude.sessions import Sessions
    tr = tmp_path / "t.jsonl"
    tr.write_text('{"type":"user"}\n{"type":"custom-title","customTitle":"glowl","sessionId":"s1"}\n'
                  '{"type":"agent-color","agentColor":"red"}\n{"type":"custom-title","customTitle":"pixowl"}\n')
    hook.handle(ev("UserPromptSubmit", transcript_path=str(tr)), now=time.time())
    p = paths.state_dir() / "claude" / "sessions" / "s1.json"
    s = json.loads(p.read_text()); s["pid"] = os.getpid(); s["transcript"] = str(tr); p.write_text(json.dumps(s))
    got = Sessions(p.parent).load()[0]
    assert got["title"] == "pixowl" and got["color"] == "red"


def test_pixowl_claude_shows_session_names(tmp_home, monkeypatch, capsys):
    from pixowl import cli
    monkeypatch.setattr(install, "is_installed", lambda: True)
    st = {**ST, "addon_info": {"claude": {"sessions": [
        {"project": "LED Display", "name": "pixowl", "state": "working", "tool": "Bash", "color": "red"},
        {"project": "shop", "name": None, "state": "finished", "tool": None, "color": None}]}}}
    _cli_status(monkeypatch, st)
    cli.main(["claude", "status"])
    out = capsys.readouterr().out
    line = next(l for l in out.splitlines() if "LED Display" in l)
    assert "pixowl" in line and "working (Bash)" in line


# ---- sessions nobody has open: Claude Code's spare processes, background sessions, hiding
def _mine(sid="s1"):
    p = paths.state_dir() / "claude" / "sessions" / f"{sid}.json"
    s = json.loads(p.read_text()); s["pid"] = os.getpid(); p.write_text(json.dumps(s))
    return p.parent


def test_a_spare_claude_process_shows_only_once_someone_types_in_it(tmp_home, monkeypatch):
    from pixowl_claude import sessions
    monkeypatch.setattr(sessions, "proc_command", lambda pid: "claude bg-spare --bg-spare /tmp/x.sock")
    hook.handle(ev("SessionStart"), now=time.time())
    d = _mine()
    assert sessions.Sessions(d).load() == [], "a warm spare isn't a session anyone has open"
    hook.handle(ev("UserPromptSubmit"), now=time.time())
    assert [s["id"] for s in sessions.Sessions(d).load()] == ["s1"]


def test_a_daemon_session_shows_only_while_its_window_is_open(tmp_home, tmp_path, monkeypatch):
    # Claude Code can move the conversation you're talking to into a daemon-hosted process
    # (--bg-pty-host); the window you typed in then shows it. Close that window and the daemon
    # keeps the conversation running with nobody looking at it: off the panel.
    from pixowl_claude import sessions
    monkeypatch.setattr(sessions, "proc_command",
                        lambda pid: "/x/claude --bg-pty-host /tmp/s.sock 188 55 -- c" if pid == 2 else "claude")
    old_tr, new_tr = tmp_path / "old.jsonl", tmp_path / "new.jsonl"
    old_tr.write_text('{"type":"agent-color","agentColor":"green"}\n'
                      '{"type":"continued-in","sessionId":"s1","continuedInSessionId":"s2"}\n')
    new_tr.write_text('{"type":"user"}\n')
    t = time.time()
    hook.handle(ev("UserPromptSubmit", sid="s1", transcript_path=str(old_tr)), now=t - 100)
    hook.handle(ev("UserPromptSubmit", sid="s2", transcript_path=str(new_tr)), now=t - 50)
    d = paths.state_dir() / "claude" / "sessions"
    for sid, pid in (("s1", 1), ("s2", 2)):
        p = d / f"{sid}.json"; s = json.loads(p.read_text()); s["pid"] = pid; p.write_text(json.dumps(s))
    monkeypatch.setattr(sessions, "pid_alive", lambda pid: True)
    got = sessions.Sessions(d).load(t)
    assert [(s["id"], s["color"]) for s in got] == [("s2", "green")]
    monkeypatch.setattr(sessions, "pid_alive", lambda pid: pid != 1)      # the window closed
    assert sessions.Sessions(d).load(t) == []


def test_a_daemon_session_nobody_opened_stays_off(tmp_home, monkeypatch):
    from pixowl_claude import sessions
    monkeypatch.setattr(sessions, "proc_command", lambda pid: "/x/claude --bg-pty-host /tmp/s.sock 188 55 -- c")
    hook.handle(ev("UserPromptSubmit"), now=time.time())
    assert sessions.Sessions(_mine()).load() == []


def test_a_session_continued_in_another_hands_over_its_tile_and_colour(tmp_home, tmp_path):
    from pixowl_claude import sessions
    old_tr, new_tr = tmp_path / "old.jsonl", tmp_path / "new.jsonl"
    old_tr.write_text('{"type":"agent-color","agentColor":"green"}\n{"type":"user"}\n'
                      '{"type":"continued-in","sessionId":"s1","continuedInSessionId":"s2"}\n')
    new_tr.write_text('{"type":"user"}\n')
    t = time.time()
    hook.handle(ev("UserPromptSubmit", sid="s1", transcript_path=str(old_tr)), now=t - 100)
    hook.handle(ev("UserPromptSubmit", sid="s2", transcript_path=str(new_tr)), now=t - 50)
    hook.handle(ev("Stop", sid="s2"), now=t - 40)
    _mine("s1"); d = _mine("s2")
    got = sessions.Sessions(d).load(t)
    assert [s["id"] for s in got] == ["s2"], "the old copy stays 'working' forever otherwise"
    assert got[0]["color"] == "green"


def test_a_hidden_session_comes_back_when_it_does_something_new(tmp_home):
    from pixowl_claude import sessions
    t = time.time()
    hook.handle(ev("UserPromptSubmit"), now=t - 10)
    hook.handle(ev("Stop"), now=t - 5)
    d = _mine()
    sessions.hide(d.parent, "s1", now=t)
    assert sessions.Sessions(d).load(t + 1) == []
    hook.handle(ev("UserPromptSubmit"), now=t + 2)
    assert [s["id"] for s in sessions.Sessions(d).load(t + 3)] == ["s1"]


def test_a_hidden_session_that_needs_you_still_shows(tmp_home):
    from pixowl_claude import sessions
    t = time.time()
    hook.handle(ev("PermissionRequest"), now=t - 5)
    d = _mine()
    sessions.hide(d.parent, "s1", now=t)
    assert [s["id"] for s in sessions.Sessions(d).load(t + 1)] == ["s1"]


def test_pixowl_claude_hide_by_colour_or_name(tmp_home, monkeypatch, capsys):
    from pixowl import cli
    from pixowl_claude import sessions
    st = {**ST, "addon_info": {"claude": {"sessions": [
        {"id": "aaa", "project": "shop", "name": None, "state": "idle", "tool": None, "color": "yellow"},
        {"id": "bbb", "project": "website", "name": "navbar", "state": "finished", "tool": None, "color": "pink"}]}}}
    _cli_status(monkeypatch, st)
    assert cli.main(["claude", "hide", "yellow"]) == 0
    assert cli.main(["claude", "hide", "navbar"]) == 0
    assert set(sessions.hidden(paths.state_dir() / "claude")) == {"aaa", "bbb"}
    assert cli.main(["claude", "hide", "purple"]) == 1
    assert "yellow" in capsys.readouterr().err


def test_a_tool_call_mid_turn_does_not_redraw_the_panel():
    # Every new GIF restarts the panel's animation, so the spark jumped on every tool call.
    from pixowl_claude.sessions import status_key
    s = {"id": "s1", "cwd": "/x", "color": "red", "view_state": "thinking", "tools": ["Read"]}
    assert status_key([s]) == status_key([{**s, "tools": ["Read", "Bash"]}])
    done = {**s, "view_state": "ready", "turn_secs": 12}
    assert status_key([done]) == status_key([{**done, "tools": ["Read", "Bash"], "turn_secs": 90}])


def test_one_session_looks_like_a_big_grid_tile_with_its_colour_bar():
    from pixowl_claude.colors import COLOR_RGB
    for state in ("thinking", "attention", "done", "ready"):
        s = {"id": "s1", "cwd": "/x", "color": "green", "view_state": state, "tools": ["Read"]}
        frames = tiles.compose([s])
        assert frames[0].tobytes() == tiles.tile_frames(s, 32, 32)[0].tobytes(), state
        bar = {frames[0].getpixel((x, 31)) for x in range(32)}
        assert bar == {tiles.sc(COLOR_RGB["green"], 0.8)}, state


def test_a_resumed_session_with_a_color_gets_no_color_hint(tmp_home, tmp_path):
    # Resuming starts a fresh session file, but the transcript remembers the /color.
    t = tmp_path / "t.jsonl"
    t.write_text('{"type":"user"}\n{"type":"agent-color","agentColor":"red"}\n')
    assert hook.handle(ev("UserPromptSubmit", transcript_path=str(t)), now=100.0) is None
    assert sess()["auto_color"] == "red"


def test_a_new_session_gets_a_color_hint(tmp_home, tmp_path):
    t = tmp_path / "t.jsonl"
    t.write_text('{"type":"user"}\n')
    assert hook.handle(ev("UserPromptSubmit", transcript_path=str(t)), now=100.0) == "cyan"
