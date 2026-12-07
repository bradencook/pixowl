from pixowl import addons, config
from pixowl.device import FakeDevice
from pixowl.screen import Layer
from pixowl.service import Service


class EP:
    def __init__(self, name, obj=None, exc=None):
        self.name, self._obj, self._exc = name, obj, exc

    def load(self):
        if self._exc:
            raise self._exc
        return self._obj


class Good:
    name = "good"

    async def start(self, ctx):
        self.ctx = ctx

    async def tick(self, now):
        self.ctx.set_layer(Layer("good", "k", b"G", active=True))

    async def stop(self):
        pass


def fake_eps(monkeypatch, eps):
    monkeypatch.setattr(addons, "_entry_points", lambda group: eps if group == "pixowl.addons" else [])


async def test_broken_addon_is_skipped(tmp_home, monkeypatch):
    fake_eps(monkeypatch, [EP("broken", exc=ImportError("boom")), EP("good", Good)])
    cfg = config.load_config()
    loaded, errors = addons.load_addons(cfg)
    assert [a.name for a in loaded] == ["good"]
    assert "boom" in errors["broken"]
    svc = Service(cfg, {}, FakeDevice(), addons=loaded)
    svc.addon_errors.update(errors)
    await addons.start_addons(svc)
    assert svc.status()["addons"]["good"] == "ok"
    assert "boom" in svc.status()["addon_errors"]["broken"]


async def test_disabled_addon_not_loaded(tmp_home, monkeypatch):
    fake_eps(monkeypatch, [EP("good", Good)])
    cfg = config.load_config()
    cfg["addons"]["good"] = {"enabled": False}
    loaded, _ = addons.load_addons(cfg)
    assert loaded == []


async def test_ctx_set_layer_reaches_service(tmp_home, monkeypatch):
    fake_eps(monkeypatch, [EP("good", Good)])
    cfg = config.load_config()
    loaded, _ = addons.load_addons(cfg)
    svc = Service(cfg, {}, FakeDevice(), addons=loaded)
    await addons.start_addons(svc)
    await svc.tick()
    assert "good" in svc.layers


async def test_ctx_cfg_section_and_save(tmp_home, monkeypatch):
    fake_eps(monkeypatch, [EP("good", Good)])
    cfg = config.load_config()
    loaded, _ = addons.load_addons(cfg)
    svc = Service(cfg, {}, FakeDevice(), addons=loaded)
    await addons.start_addons(svc)
    ctx = loaded[0].ctx
    ctx.cfg["x"] = 1
    ctx.save_cfg()
    assert config.load_config()["addons"]["good"]["x"] == 1
    assert ctx.brightness_mode == "manual"
