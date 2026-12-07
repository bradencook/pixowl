from pixowl.gallerymap import GalleryMap


def test_old_state_becomes_a_slot_map():
    st = {"gallery_slots": ["aa", "bb", "cc"], "gallery_count": 3, "gallery_sizes": {"bb": 900}}
    g = GalleryMap(st)
    assert g.slots() == [1, 2, 3]
    assert g.listing() == [{"slot": 1, "name": None}, {"slot": 2, "name": None}, {"slot": 3, "name": None}]
    assert g.hash(2) == "bb" and g.total_bytes() == 900
    assert "gallery_slots" not in st and "gallery_count" not in st      # converted once


def test_count_only_state_still_counts():
    g = GalleryMap({"gallery_count": 7})
    assert g.slots() == list(range(1, 8)) and g.hash(3) is None


def test_free_slots_fill_gaps_first_and_stop_at_the_limit():
    st = {}
    g = GalleryMap(st)
    for s in (1, 2, 4):
        g.put(s, f"h{s}", f"{s}.png", 100)
    assert g.free_slots(3) == [3, 5, 6]
    assert len(g.free_slots(99)) == 29 - 3
    g.drop(2)
    assert g.slots() == [1, 4] and g.listing()[1] == {"slot": 4, "name": "4.png"}
    assert st["gallery_map"] == {"1": {"hash": "h1", "name": "1.png", "size": 100},
                                 "4": {"hash": "h4", "name": "4.png", "size": 100}}
