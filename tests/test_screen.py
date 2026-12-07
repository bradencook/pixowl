from pixowl.screen import Layer, Overlay, ScreenState, decide

NOW = 10_000.0


def st(**kw):
    base = dict(pinned={"kind": "auto"}, overlay=None, layers={}, idle="owl", idle_after_s=600,
                last_active=NOW, gallery_ready=False)
    base.update(kw)
    return ScreenState(**base)


def lay(name, attention=False, active=True, priority=0):
    return Layer(name=name, key=f"{name}-k", gif=b"G", attention=attention, active=active, priority=priority)


def test_attention_beats_pinned_clock():
    s = decide(st(pinned={"kind": "clock"}, layers={"c": lay("c", attention=True)}), NOW)
    assert s.kind == "attention" and s.payload.name == "c"


def test_attention_cuts_overlay():
    ov = Overlay(op="say", params={"text": "hi"}, until=NOW + 5, key="o1")
    s = decide(st(overlay=ov, layers={"c": lay("c", attention=True)}), NOW)
    assert s.kind == "attention"


def test_overlay_beats_pinned():
    ov = Overlay(op="say", params={"text": "hi"}, until=NOW + 5, key="o1")
    s = decide(st(overlay=ov, pinned={"kind": "clock"}), NOW)
    assert s.kind == "overlay" and s.payload is ov


def test_expired_overlay_ignored():
    ov = Overlay(op="say", params={}, until=NOW - 1, key="o1")
    assert decide(st(overlay=ov, pinned={"kind": "clock"}), NOW).kind == "pinned"


def test_pinned_hides_normal_layers():
    s = decide(st(pinned={"kind": "gallery"}, layers={"c": lay("c")}), NOW)
    assert s.kind == "pinned" and s.payload == {"kind": "gallery"}


def test_auto_shows_top_priority_layer():
    s = decide(st(layers={"a": lay("a", priority=1), "b": lay("b", priority=5)}), NOW)
    assert s.kind == "layer" and s.payload.name == "b"


def test_inactive_layers_fall_to_idle_after_timeout():
    s = decide(st(layers={"c": lay("c", active=False)}, last_active=NOW - 601), NOW)
    assert s.kind == "idle" and s.payload == "owl"


def test_inactive_layers_still_shown_within_timeout():
    s = decide(st(layers={"c": lay("c", active=False)}, last_active=NOW - 30), NOW)
    assert s.kind == "layer"


def test_idle_gallery_needs_gallery_ready():
    assert decide(st(idle="gallery", gallery_ready=False), NOW).payload == "clock"
    assert decide(st(idle="gallery", gallery_ready=True), NOW).payload == "gallery"


def test_idle_owl():
    assert decide(st(idle="owl"), NOW).payload == "owl"


def test_idle_clock():
    assert decide(st(idle="clock"), NOW).payload == "clock"


def test_keys_change_with_content():
    a = decide(st(layers={"c": lay("c")}), NOW)
    b = decide(st(layers={"c": Layer("c", "other", b"G")}), NOW)
    assert a.key != b.key
