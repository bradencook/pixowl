import pytest


@pytest.fixture
def tmp_home(tmp_path, monkeypatch):
    """Point pixowl's config/state dirs at a temp folder."""
    cfg, state = tmp_path / "config", tmp_path / "state"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg))
    monkeypatch.setenv("XDG_STATE_HOME", str(state))
    return tmp_path
