import pytest

from pixowl import cli
from pixowl.client import Client, PixowlError


class Log(list):
    fake = None


@pytest.fixture
def calls(tmp_home, monkeypatch):
    log = Log()

    def fake_request(self, method, path, body=None, timeout=20):
        log.append((method, path, body))
        if getattr(fake_request, "fail", None):
            raise fake_request.fail
        return {"ok": True, "applied": True, "connected": True, "paused": False, "pinned": {"kind": "auto"},
                "idle": "owl", "error": "", "warnings": [], "addons": {}, "screen": "idle", "brightness": 20}

    monkeypatch.setattr(Client, "request", fake_request)
    monkeypatch.setattr(Client, "ensure_service", lambda self, timeout=5: None)
    log.fake = fake_request
    return log


def test_say_builds_overlay_request(calls):
    assert cli.main(["say", "hello", "--color", "#28e678", "--secs", "4"]) == 0
    m, path, body = calls[-1]
    assert (m, path) == ("POST", "/v1/overlay")
    assert body == {"op": "say", "text": "hello", "color": "28e678", "rainbow": 0, "anim": "scroll_left",
                    "speed": 75, "secs": 4.0}


def test_mode_gallery_sends_absolute_paths(calls, tmp_path, monkeypatch):
    (tmp_path / "a.gif").write_bytes(b"x"); (tmp_path / "b.png").write_bytes(b"x")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["mode", "gallery", "a.gif", ".", "--every", "20", "--knockout", "--tempo", "0.6"]) == 0
    m, path, body = calls[-1]
    assert (m, path) == ("PUT", "/v1/mode")
    assert body["kind"] == "gallery" and body["every"] == 20 and body["knockout"] is True and body["tempo"] == 0.6
    assert body["items"][0] == str(tmp_path / "a.gif")
    assert all(p.startswith("/") for p in body["items"]) and len(body["items"]) == 3


def test_paused_message_and_exit_code(calls, capsys):
    calls.fake.fail = PixowlError("paused", 409)
    assert cli.main(["say", "hi"]) == 1
    assert "pixowl is paused" in capsys.readouterr().err


def test_unreachable_message_and_exit_code(calls, capsys):
    calls.fake.fail = PixowlError("panel not reachable", 503)
    assert cli.main(["on"]) == 1
    assert "panel not reachable" in capsys.readouterr().err


def test_help_lists_commands(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--help"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    assert "setup" in out and "mode" in out and "idle" in out


def test_idle_and_clock_style(calls):
    assert cli.main(["idle", "gallery"]) == 0 and calls[-1] == ("PUT", "/v1/idle", {"kind": "gallery"})
    assert cli.main(["clock-style", "custom"]) == 0 and calls[-1] == ("PUT", "/v1/clock-style", {"style": "custom"})
    assert cli.main(["clock-style", "3"]) == 0 and calls[-1][2] == {"style": 3}


def test_brightness_variants(calls):
    cli.main(["brightness", "auto"]); assert calls[-1][2] == {"mode": "auto"}
    cli.main(["brightness", "7"]); assert calls[-1][2] == {"level": 7}


def test_mode_and_show_allow_long_uploads(tmp_home, tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(Client, "request", lambda self, m, p, body=None, timeout=20: seen.append((p, timeout)) or
                        {"ok": True, "applied": True})
    monkeypatch.setattr(Client, "ensure_service", lambda self, timeout=5: None)
    (tmp_path / "a.gif").write_bytes(b"x")
    cli.main(["mode", "gallery", str(tmp_path / "a.gif")])
    cli.main(["show", str(tmp_path / "a.gif")])
    t = dict(seen)
    assert t["/v1/mode"] >= 600 and t["/v1/overlay"] >= 120


# ---------------------------------------------------------------- self-documenting help
def _subparsers(ap):
    import argparse
    for act in ap._actions:
        if isinstance(act, argparse._SubParsersAction):
            return act.choices
    return {}


def test_every_command_and_option_explains_itself():
    ap = cli.build_parser()
    missing = []
    for name, p in _subparsers(ap).items():
        if not p.description:
            missing.append(f"{name}: no description")
        for act in p._actions:
            if act.dest != "help" and not act.help:
                missing.append(f"{name} {'/'.join(act.option_strings) or act.dest}: no help")
    assert not missing, "\n".join(missing)


def _help(capsys, *argv):
    with pytest.raises(SystemExit):
        cli.main([*argv, "--help"])
    return capsys.readouterr().out


def test_help_lists_the_names_you_can_use(capsys):
    from pixowl.render.effects import EFFECTS
    out = _help(capsys, "effect")
    assert all(e in out for e in EFFECTS)
    out = _help(capsys, "say")
    assert all(a in out for a in ("scroll_left", "static", "blink", "fade", "snowflake", "scroll_up"))
    out = _help(capsys, "clock")
    assert "0-8" in out and "custom" in out


def test_help_says_how_to_keep_something_up(capsys):
    for cmd in ("say", "emoji", "show", "effect", "clock"):
        out = _help(capsys, cmd)
        assert "0" in out and "until" in out, cmd
        assert "example" in out.lower(), cmd
    assert "--secs 0" in _help(capsys)


def test_help_shows_defaults(capsys):
    out = _help(capsys, "show")
    assert "default: 10" in out


def test_unknown_effect_is_rejected_with_the_list(calls, capsys):
    with pytest.raises(SystemExit):
        cli.main(["effect", "lava"])
    assert "plasma" in capsys.readouterr().err
    assert calls == []


def test_secs_zero_pins_instead_of_timing_out(calls, tmp_path):
    (tmp_path / "a.gif").write_bytes(b"x")
    cli.main(["emoji", "🦉", "--secs", "0"])
    assert calls[-1] == ("PUT", "/v1/mode", {"kind": "emoji", "text": "🦉"})
    cli.main(["effect", "fire", "--secs", "0"])
    assert calls[-1] == ("PUT", "/v1/mode", {"kind": "effect", "name": "fire"})
    cli.main(["show", str(tmp_path / "a.gif"), "--secs", "0", "--knockout"])
    assert calls[-1] == ("PUT", "/v1/mode", {"kind": "show", "path": str(tmp_path / "a.gif"),
                                             "knockout": True, "fit": "crop"})
    cli.main(["say", "hi", "--secs", "0"])
    m, path, body = calls[-1]
    assert (m, path, body["kind"], body["text"]) == ("PUT", "/v1/mode", "say", "hi")
    cli.main(["clock", "--secs", "0", "--style", "3"])
    assert calls[-1] == ("PUT", "/v1/mode", {"kind": "clock", "style": 3})


def test_mode_emoji(calls):
    cli.main(["mode", "emoji", "🦉"])
    assert calls[-1] == ("PUT", "/v1/mode", {"kind": "emoji", "text": "🦉"})


def test_idle_after(calls, capsys):
    assert cli.main(["idle", "owl", "--after", "5"]) == 0
    assert calls[-1] == ("PUT", "/v1/idle", {"kind": "owl", "after_min": 5.0})
    assert cli.main(["idle", "--after", "0"]) == 0
    assert calls[-1] == ("PUT", "/v1/idle", {"after_min": 0.0})
    capsys.readouterr()
    cli.main(["idle"])
    assert capsys.readouterr().out.strip() == "falls back to owl after 10 min without add-on activity"


def test_mode_owl(calls):
    cli.main(["mode", "owl"])
    assert calls[-1] == ("PUT", "/v1/mode", {"kind": "owl"})


def test_mode_gallery_with_no_files_asks_for_the_saved_one(calls):
    assert cli.main(["mode", "gallery"]) == 0
    m, path, body = calls[-1]
    assert (m, path, body["kind"], body["items"]) == ("PUT", "/v1/mode", "gallery", [])


@pytest.fixture
def gallery_calls(calls, monkeypatch):
    real = calls.fake

    def fake(self, method, path, body=None, timeout=20):
        if path == "/v1/gallery":
            calls.append((method, path, body))
            return {"items": [{"slot": 1, "name": "cat.gif"}, {"slot": 4, "name": None}]}
        return real(self, method, path, body, timeout)
    monkeypatch.setattr(Client, "request", fake)
    return calls


def test_gallery_lists_slots(gallery_calls, capsys):
    assert cli.main(["gallery"]) == 0
    out = capsys.readouterr().out
    assert " 1  cat.gif" in out and " 4  (unknown file)" in out


def test_gallery_remove_add_play(gallery_calls, tmp_path):
    cli.main(["gallery", "remove", "2", "5"])
    assert gallery_calls[-1] == ("POST", "/v1/gallery/remove", {"slots": [2, 5]})
    (tmp_path / "a.gif").write_bytes(b"x")
    cli.main(["gallery", "add", str(tmp_path / "a.gif"), "--every", "20"])
    m, path, body = gallery_calls[-1]
    assert (m, path, body["kind"], body["add"], body["every"]) == ("PUT", "/v1/mode", "gallery", True, 20)
    cli.main(["gallery", "play"])
    assert gallery_calls[-1] == ("PUT", "/v1/mode", {"kind": "gallery"})


def test_unpin(calls):
    assert cli.main(["unpin"]) == 0
    assert calls[-1] == ("PUT", "/v1/mode", {"kind": "auto"})


def test_status_says_what_auto_means(calls, capsys):
    cli.main(["status"])
    out = capsys.readouterr().out
    assert "nothing" in out and "add-on screens" in out
    assert "fallback   owl after 10 min without add-on activity" in out


def test_idle_help_talks_about_falling_back(capsys):
    out = _help(capsys, "idle")
    assert "falls back" in out and "gallery" in out and "clock" in out


def test_busy_panel_is_not_reported_as_paused(calls, capsys):
    calls.fake.fail = PixowlError("the panel is being drawn by snake", 409)
    assert cli.main(["say", "hi"]) == 1
    err = capsys.readouterr().err
    assert "snake" in err and "paused" not in err


def test_service_stop_waits_until_the_old_service_is_gone(tmp_home, monkeypatch):
    answers = iter([True, True, True, False])
    monkeypatch.setattr(Client, "reachable", lambda self: next(answers))
    monkeypatch.setattr(Client, "request", lambda self, m, p, body=None, timeout=20: {"ok": True})
    monkeypatch.setattr(cli, "_sleep", lambda s: None)
    assert cli.main(["service", "stop"]) == 0
    assert next(answers, "done") == "done", "kept checking until the service was gone"


def test_say_fit_draws_the_message_itself(calls):
    assert cli.main(["say", "HALF OFF RUGS", "--fit", "--color", "ffc800", "--secs", "5"]) == 0
    m, path, body = calls[-1]
    assert (m, path) == ("POST", "/v1/overlay")
    assert body == {"op": "message", "text": "HALF OFF RUGS", "color": "ffc800", "style": "fit", "secs": 5.0}


def test_say_fit_with_secs_0_pins_it(calls):
    assert cli.main(["say", "OPEN", "--fit", "--rainbow", "1", "--secs", "0"]) == 0
    m, path, body = calls[-1]
    assert (m, path, body) == ("PUT", "/v1/mode", {"kind": "message", "text": "OPEN", "color": "rainbow",
                                                    "style": "fit"})


def test_web_prints_the_local_link_when_only_this_computer_can_reach_it(tmp_home, capsys):
    assert cli.main(["web"]) == 0
    out = capsys.readouterr().out
    assert "http://127.0.0.1:7695/" in out and "token" in out


def test_web_prints_a_link_with_the_key_on_a_network(tmp_home, capsys, monkeypatch):
    from pixowl import config as cfgmod
    cfg = cfgmod.load_config()
    cfg["api"].update(host="0.0.0.0", token="tok3n")
    cfgmod.save_config(cfg)
    monkeypatch.setattr(cli, "_lan_names", lambda: ["shop-pi.local", "192.168.1.20"])
    assert cli.main(["web"]) == 0
    out = capsys.readouterr().out
    assert "http://shop-pi.local:7695/#key=tok3n" in out and "http://192.168.1.20:7695/#key=tok3n" in out


def test_status_after_a_drop_says_what_pixowl_does_not_know(capsys):
    import time
    at = time.mktime((2026, 12, 8, 8, 12, 0, 0, 0, -1))
    cli._print_status({"connected": False, "showing": None, "power": "unknown", "link_dropped_at": at,
                       "pinned": {"kind": "auto"}, "idle": "owl", "brightness": 26})
    out = capsys.readouterr().out
    assert "dropped at 08:12" in out and "unknown" in out
    assert "LEDs off" not in out
    # reconnected but nothing drawn yet: still unknown
    cli._print_status({"connected": True, "showing": None, "power": "unknown", "link_dropped_at": at,
                       "pinned": {"kind": "auto"}, "idle": "owl", "brightness": 26})
    out = capsys.readouterr().out
    assert "dropped at 08:12" in out and "showing    unknown" in out


def test_status_asks_the_service_to_check_the_link(calls):
    cli.main(["status"])
    assert calls[-1][:2] == ("GET", "/v1/status?check=1")


def test_status_says_when_the_panel_answered(capsys):
    import time
    cli._print_status({"connected": True, "link_checked_at": time.time(), "power": "on",
                       "pinned": {"kind": "auto"}, "idle": "owl", "brightness": 26})
    assert "answered just now" in capsys.readouterr().out
