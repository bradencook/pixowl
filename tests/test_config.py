from glowl import config, paths


def test_paths_honour_xdg(tmp_home):
    assert paths.config_path() == tmp_home / "config" / "glowl" / "config.toml"
    assert paths.state_path() == tmp_home / "state" / "glowl" / "state.json"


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
    cfg["_error"] = "x"
    config.save_config(cfg)
    again = config.load_config()
    assert "_error" not in again
    assert again["display"]["brightness"] == 9


def test_state_roundtrip(tmp_home):
    assert config.load_state() == {}
    config.save_state({"gallery_count": 7})
    assert config.load_state() == {"gallery_count": 7}
