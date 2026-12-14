import pytest


@pytest.fixture
def tmp_home(tmp_path, monkeypatch):
    """Point pixowl's config/state dirs, and the home folder (launchd/systemd files), at a temp folder."""
    cfg, state = tmp_path / "config", tmp_path / "state"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg))
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    return tmp_path
