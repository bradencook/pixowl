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


def test_paused_message_and_exit_code(calls, capsys):
    calls.fake.fail = PixowlError("paused", 409)
    assert cli.main(["say", "hi"]) == 1
    assert "pixowl is paused" in capsys.readouterr().err


def test_unreachable_message_and_exit_code(calls, capsys):
    calls.fake.fail = PixowlError("panel not reachable", 503)
    assert cli.main(["on"]) == 1
    assert "panel not reachable" in capsys.readouterr().err


def test_brightness_variants(calls):
    cli.main(["brightness", "auto"]); assert calls[-1][2] == {"mode": "auto"}
    cli.main(["brightness", "7"]); assert calls[-1][2] == {"level": 7}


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


def test_idle_after(calls, capsys):
    assert cli.main(["idle", "owl", "--after", "5"]) == 0
    assert calls[-1] == ("PUT", "/v1/idle", {"kind": "owl", "after_min": 5.0})
    assert cli.main(["idle", "--after", "0"]) == 0
    assert calls[-1] == ("PUT", "/v1/idle", {"after_min": 0.0})
    capsys.readouterr()
    cli.main(["idle"])
    assert capsys.readouterr().out.strip() == "falls back to owl after 10 min without add-on activity"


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


def test_web_prints_plain_links_on_a_network(tmp_home, capsys, monkeypatch):
    from pixowl import config as cfgmod
    cfg = cfgmod.load_config()
    cfg["api"].update(host="0.0.0.0")
    cfgmod.save_config(cfg)
    monkeypatch.setattr(cli, "_lan_names", lambda: ["shop-pi.local", "192.168.1.20"])
    assert cli.main(["web"]) == 0
    out = capsys.readouterr().out
    assert "http://shop-pi.local:7695/\n" in out and "http://192.168.1.20:7695/\n" in out and "key" not in out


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


# ---------------------------------------------------------------- showing things stays
def test_say_emoji_and_clock_stay_until_something_else(calls):
    assert cli.main(["say", "hello", "--color", "#28e678"]) == 0
    assert calls[-1] == ("PUT", "/v1/mode", {"kind": "say", "text": "hello", "color": "28e678", "rainbow": 0,
                                             "anim": "scroll_left", "speed": 75})
    cli.main(["emoji", "🦉"])
    assert calls[-1] == ("PUT", "/v1/mode", {"kind": "emoji", "text": "🦉"})
    cli.main(["clock", "--style", "8"])
    assert calls[-1] == ("PUT", "/v1/mode", {"kind": "clock", "style": 8})


def test_for_shows_it_briefly(calls):
    cli.main(["say", "hi", "--for", "4"])
    m, path, body = calls[-1]
    assert (m, path, body["op"], body["secs"]) == ("POST", "/v1/overlay", "say", 4.0)
    cli.main(["clock", "--style", "3", "--for", "10"])
    assert calls[-1] == ("POST", "/v1/overlay", {"op": "clock", "style": 3, "secs": 10.0})


def test_say_fit_draws_the_message_itself(calls):
    assert cli.main(["say", "HALF OFF RUGS", "--fit", "--color", "ffc800", "--for", "5"]) == 0
    assert calls[-1] == ("POST", "/v1/overlay", {"op": "message", "text": "HALF OFF RUGS", "color": "ffc800",
                                                 "style": "fit", "secs": 5.0})
    cli.main(["say", "OPEN", "--fit", "--rainbow", "1"])
    assert calls[-1] == ("PUT", "/v1/mode", {"kind": "message", "text": "OPEN", "color": "rainbow", "style": "fit"})


def test_auto_goes_back_to_normal(calls):
    assert cli.main(["auto"]) == 0
    assert calls[-1] == ("PUT", "/v1/mode", {"kind": "auto"})


# ---------------------------------------------------------------- the library
BUILTINS = [{"id": "b-owl", "name": "Owl", "builtin": True}, {"id": "b-clock", "name": "Clock", "builtin": True},
            {"id": "b-fire", "name": "Fire", "builtin": True}]


@pytest.fixture
def lib(tmp_home, monkeypatch):
    """A fake service with a library: pictures land in it, a pick is 'shown' at once."""
    state = {"items": [{"id": "c1", "name": "Cat", "builtin": False, "kind": "picture"},
                       {"id": "d1", "name": "Dog", "builtin": False, "kind": "picture"},
                       {"id": "d2", "name": "Doughnut", "builtin": False, "kind": "picture"}] + BUILTINS,
             "showing": [], "log": []}

    def fake(self, method, path, body=None, timeout=20):
        state["log"].append((method, path, body))
        if path == "/v1/library":
            return {"items": state["items"], "showing": state["showing"], "connected": True}
        if path == "/v1/library/pictures":
            item = {"id": f"n{len(state['items'])}", "name": body["name"], "builtin": False, "kind": "picture"}
            state["items"].insert(0, item)
            return {"item": item}
        if path == "/v1/showing":
            state["showing"] = body["items"]
        if method == "DELETE":
            state["items"] = [i for i in state["items"] if path.rsplit("/", 1)[1] != i["id"]]
        return {"ok": True}
    monkeypatch.setattr(Client, "request", fake)
    monkeypatch.setattr(Client, "ensure_service", lambda self, timeout=5: None)
    return state


def _gif(path, colours=((255, 0, 0), (0, 0, 255))):
    from PIL import Image
    frames = [Image.new("RGB", (64, 64), c) for c in colours]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=120, loop=0)
    return path


def test_show_names_takes_turns_and_matches_any_capitals_and_the_start_of_a_name(lib, capsys):
    assert cli.main(["show", "cat", "FIRE", "doug"]) == 0
    assert lib["log"][-2] == ("PUT", "/v1/showing", {"items": ["c1", "b-fire", "d2"]})
    assert "showing" in capsys.readouterr().out


def test_an_ambiguous_or_unknown_name_explains(lib, capsys):
    assert cli.main(["show", "do"]) == 1
    assert "Dog" in capsys.readouterr().err
    assert cli.main(["show", "zebra"]) == 1
    assert "pixowl list" in capsys.readouterr().err
    assert not [c for c in lib["log"] if c[1] == "/v1/showing"]


def test_show_a_file_saves_its_32x32_frames_then_shows_it(lib, tmp_path):
    import base64, io
    from PIL import Image
    assert cli.main(["show", str(_gif(tmp_path / "party.gif")), "--knockout"]) == 0
    up = [c for c in lib["log"] if c[1] == "/v1/library/pictures"][0][2]
    assert up["name"] == "party" and up["delays"] == [120, 120]
    with Image.open(io.BytesIO(base64.b64decode(up["strip_png_b64"]))) as im:
        assert im.size == (64, 32)                      # two 32x32 frames, not the 64x64 original
    assert lib["showing"] == [lib["items"][0]["id"]]


def test_show_for_takes_one_thing(lib):
    assert cli.main(["show", "owl", "--for", "10"]) == 0
    assert lib["log"][-1] == ("POST", "/v1/overlay", {"op": "item", "id": "b-owl", "secs": 10.0})
    assert cli.main(["show", "cat", "dog", "--for", "10"]) == 1


def test_add_saves_a_folder_and_list_marks_what_is_showing(lib, tmp_path, capsys):
    _gif(tmp_path / "a.gif"); _gif(tmp_path / "b.gif"); (tmp_path / "notes.txt").write_text("x")
    assert cli.main(["add", str(tmp_path)]) == 0
    assert [c[2]["name"] for c in lib["log"] if c[1] == "/v1/library/pictures"] == ["a", "b"]
    assert cli.main(["add", str(tmp_path), "--name", "x"]) == 1      # --name is for one file
    lib["showing"] = ["c1"]
    capsys.readouterr()
    cli.main(["list"])
    out = capsys.readouterr().out
    assert "▶ Cat" in out and "  Dog" in out and "fire" in out


def test_remove_deletes_saved_things_but_not_builtins(lib, capsys):
    assert cli.main(["remove", "cat"]) == 0
    assert ("DELETE", "/v1/library/c1", None) in lib["log"]
    assert cli.main(["remove", "owl"]) == 1
    assert "built in" in capsys.readouterr().err


# ---------------------------------------------------------------- driving another pixowl
def test_parse_link_takes_what_pixowl_web_prints():
    assert cli.parse_link("http://pixowl.local:7695/") == "http://pixowl.local:7695"
    assert cli.parse_link("pixowl.local") == "http://pixowl.local"            # like a browser: no port means 80
    assert cli.parse_link("http://pixowl.local/#key=abc") == "http://pixowl.local"   # a link from older pixowl
    assert cli.parse_link("192.168.1.20:8000") == "http://192.168.1.20:8000"


def test_connect_sends_display_commands_there_and_local_comes_back(tmp_home, monkeypatch, capsys):
    seen = []

    def fake(self, method, path, body=None, timeout=20):
        seen.append((self.base_url, path))
        return {"ok": True, "connected": True}
    monkeypatch.setattr(Client, "request", fake)
    started = []
    monkeypatch.setattr(Client, "ensure_service", lambda self, timeout=5: started.append(1))
    assert cli.main(["connect", "http://pixowl.local:7695/"]) == 0
    cli.main(["say", "hi"])
    assert seen[-1] == ("http://pixowl.local:7695", "/v1/mode") and not started
    assert cli._remote() == {"url": "http://pixowl.local:7695"}
    assert cli.main(["connect", "--local"]) == 0
    cli.main(["say", "hi"])
    assert seen[-1][0] == "http://127.0.0.1:7695" and started


def test_connect_saves_nothing_when_the_other_pixowl_does_not_answer(tmp_home, monkeypatch, capsys):
    def fail(self, *a, **kw):
        raise PixowlError("pixowl service is not running", 0)
    monkeypatch.setattr(Client, "request", fail)
    assert cli.main(["connect", "nowhere.local"]) == 1
    assert cli._remote() == {}
    assert "pixowl web on" in capsys.readouterr().err


def test_web_on_opens_it_to_the_network_and_restarts_the_service(tmp_home, monkeypatch, capsys):
    from pixowl import config as cfgmod, servicemgr
    monkeypatch.setattr(Client, "reachable", lambda self: False)
    starts = []
    monkeypatch.setattr(servicemgr, "start", lambda client: starts.append(client))
    monkeypatch.setattr(cli, "_lan_names", lambda: ["shop-pi.local"])
    assert cli.main(["web", "on"]) == 0
    api_cfg = cfgmod.load_config()["api"]
    assert api_cfg == {"host": "0.0.0.0", "port": 7695} and starts
    assert "http://shop-pi.local:7695/\n" in capsys.readouterr().out
    cfgmod.save_config({**cfgmod.load_config(), "api": {**api_cfg, "port": 80}})
    assert cli.main(["web"]) == 0
    assert "http://shop-pi.local/\n" in capsys.readouterr().out
    assert cli.main(["web", "off"]) == 0
    assert cfgmod.load_config()["api"]["host"] == "127.0.0.1"
    assert "Only this computer" in capsys.readouterr().out


def test_help_lists_names_and_says_how_to_show_briefly(capsys):
    from pixowl.render.effects import EFFECTS
    out = _help(capsys, "show")
    assert all(e in out for e in EFFECTS) and "--for" in out
    for cmd in ("say", "emoji", "show", "clock"):
        out = _help(capsys, cmd)
        assert "--for" in out and "example" in out.lower(), cmd
    out = _help(capsys)
    for verb in ("show", "add", "list", "remove", "auto", "connect", "web"):
        assert verb in out
    for gone in ("mode", "gallery", "unpin", "clock-style", "playlist"):
        assert f"  {gone} " not in out, gone


def test_connect_to_a_pixowl_that_turns_us_away_says_what_to_do(tmp_home, monkeypatch, capsys):
    def refuse(self, *a, **kw):
        raise PixowlError("unauthorized", 401)
    monkeypatch.setattr(Client, "request", refuse)
    assert cli.main(["connect", "pixowl.local"]) == 1
    err = capsys.readouterr().err
    assert "turned this computer away" in err and "pixowl web on" in err
    assert cli._remote() == {}


def test_clock_picture_names_a_saved_picture(lib):
    assert cli.main(["clock", "--picture", "cat"]) == 0
    assert ("PUT", "/v1/mode", {"kind": "clock", "style": "picture", "picture": "c1"}) in lib["log"]


def test_add_grid_reads_grid_paper_art(lib, tmp_path, monkeypatch):
    from pixowl import library
    seen = {}
    monkeypatch.setattr(library, "strip_from_file", lambda p, **kw: (seen.update(kw), (b"png", [1000]))[1])
    f = tmp_path / "art.png"
    f.write_bytes(b"x")
    cli.main(["add", str(f), "--grid"])
    assert seen.get("grid") is True


def test_brightness_that_is_not_a_level_says_what_is_allowed(tmp_home, monkeypatch, capsys):
    monkeypatch.setattr(Client, "ensure_service", lambda self, timeout=5: None)
    monkeypatch.setattr(Client, "request", lambda self, m, p, body=None, timeout=20: {"ok": True})
    for bad in ("abc", "150", "-3"):
        assert cli.main(["brightness", "--", bad] if bad.startswith("-") else ["brightness", bad]) == 1
        assert "0-100, auto or manual" in capsys.readouterr().err
    assert cli.main(["brightness", "40"]) == 0


def test_a_missing_picture_file_is_called_that_not_an_unknown_name(tmp_home, monkeypatch, capsys):
    monkeypatch.setattr(Client, "ensure_service", lambda self, timeout=5: None)
    monkeypatch.setattr(Client, "request", lambda self, m, p, body=None, timeout=20: {"items": []})
    assert cli.main(["show", "~/Pictures/nope.gif"]) == 1
    assert "no picture at ~/Pictures/nope.gif" in capsys.readouterr().err
    assert cli.main(["add", "nope.png"]) == 1
    assert "no picture at nope.png" in capsys.readouterr().err
    assert cli.main(["show", "cat"]) == 1
    assert "nothing saved called 'cat'" in capsys.readouterr().err
