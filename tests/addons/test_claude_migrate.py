import json
import shutil
from pathlib import Path

from PIL import Image

from pixowl import config, paths
from pixowl.device import FakeDevice
from pixowl.render.gallery import GALLERY_ENCODER, item_hash
from pixowl.service import Service
from pixowl_claude.migrate import migrate

LEGACY = Path(__file__).parent.parent / "data" / "legacy_config.json"


def legacy_copy(tmp_path, **changes):
    data = json.loads(LEGACY.read_text())
    data.update(changes)
    p = tmp_path / "legacy" / "config.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data))
    return p


def test_migrate_maps_fields(tmp_home, tmp_path):
    migrate(legacy_copy(tmp_path))
    cfg, state = config.load_config(), config.load_state()
    assert cfg["device"]["address"] == "00000000-0000-0000-0000-000000000000"
    d = cfg["display"]
    assert (d["brightness"], d["brightness_mode"], d["clock_style"], d["clock_show_date"],
            d["idle"], d["idle_after_min"]) == (25, "auto", 4, False, "gallery", 12)
    assert cfg["gallery"]["max_kb"] == 250
    ml = cfg["addons"]["macos_light"]
    assert ml["brightness_anchors"] == [[0.034, 1], [0.6, 30]] and ml["brightness_schedule"]["day"] == 35
    cl = cfg["addons"]["claude"]
    assert (cl["terminal_tint"], cl["keep_awake"], cl["tint_strength"]) == (True, False, 0.2)
    assert state["gallery_slots"] == ["570ce906642a6348", "a0189f597c7ce6e1"] and state["gallery_count"] == 2


def test_migrate_status_becomes_auto(tmp_home, tmp_path):
    migrate(legacy_copy(tmp_path))
    assert config.load_config()["pinned"] == {"kind": "auto"}


async def test_migrate_copies_pinned_items_and_keeps_hashes(tmp_home, tmp_path):
    old = tmp_path / "legacy" / "pinned" / "gallery-1"
    old.mkdir(parents=True)
    items = []
    for i in range(2):
        p = old / f"{i:03d}-pic.png"
        Image.new("RGB", (32, 32), (60 * i + 30, 10, 10)).save(p)
        items.append(str(p))
    opts = [30.0, "crop", False, GALLERY_ENCODER, 250, 1.0]
    pinned = {"kind": "gallery", "items": items, "every": 30.0, "fit": "crop", "knockout": False, "tempo": 1.0}
    src = legacy_copy(tmp_path, pinned=pinned, gallery_slots=[item_hash(p, opts) for p in items])
    migrate(src)
    shutil.rmtree(old)  # the copies must not depend on the old folder
    cfg, state = config.load_config(), config.load_state()
    new_items = cfg["pinned"]["items"]
    assert len(new_items) == 2 and all(Path(p).is_relative_to(paths.pinned_dir()) and Path(p).exists() for p in new_items)
    dev = FakeDevice()
    await dev.connect()
    svc = Service(cfg, state, dev)
    await svc.draw_pinned(cfg["pinned"])          # an older-style pin with items: same hashes, no uploads
    assert not [c for c in dev.calls if c[0] == "send_gif"]
    assert ("play_slots", ([1, 2],)) in dev.calls


def test_dry_run_writes_nothing(tmp_home, tmp_path):
    summary = migrate(legacy_copy(tmp_path), dry_run=True)
    assert summary["display"]["idle"] == "gallery"
    assert not paths.config_path().exists() and not paths.state_path().exists()
