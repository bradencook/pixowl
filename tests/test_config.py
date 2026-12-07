import pytest

from pixowl import config, paths


def test_paths_honour_xdg(tmp_home):
    assert paths.config_path() == tmp_home / "config" / "pixowl" / "config.toml"
    assert paths.state_path() == tmp_home / "state" / "pixowl" / "state.json"


def test_missing_config_gives_defaults(tmp_home):
    cfg = config.load_config()
    assert cfg["api"]["port"] == 7695
    assert "_error" not in cfg


def test_partial_config_deep_merges(tmp_home):
    p = paths.config_path()
    p.parent.mkdir(parents=True)
    p.write_text("[display]\nbrightness = 5\n")
    cfg = config.load_config()
    assert cfg["display"]["brightness"] == 5
    assert cfg["display"]["idle"] == "owl"


def test_invalid_toml_reports_error(tmp_home):
    p = paths.config_path()
    p.parent.mkdir(parents=True)
    p.write_text("[display")
    cfg = config.load_config()
    assert cfg["_error"]
    assert cfg["api"]["port"] == 7695


def test_save_roundtrip_drops_private_keys(tmp_home):
    cfg = config.load_config()
    cfg["display"]["brightness"] = 9
    cfg["_scratch"] = "x"; cfg["display"]["_current_brightness"] = 3
    config.save_config(cfg)
    again = config.load_config()
    assert "_scratch" not in again and "_current_brightness" not in again["display"]
    assert again["display"]["brightness"] == 9


def test_state_roundtrip(tmp_home):
    assert config.load_state() == {}
    config.save_state({"gallery_count": 7})
    assert config.load_state() == {"gallery_count": 7}


def test_save_refuses_to_overwrite_a_broken_config(tmp_home):
    from pixowl import paths
    paths.ensure_dirs()
    broken = '[device]\naddress = "00000000-0000-0000-0000-000000000000"\n[display\n'
    paths.config_path().write_text(broken)
    cfg = config.load_config()
    assert cfg.get("_error")
    cfg["display"]["idle"] = "clock"
    with pytest.raises(ValueError, match="config.toml"):
        config.save_config(cfg)
    assert paths.config_path().read_text() == broken
