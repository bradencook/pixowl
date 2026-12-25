"""Which saved panel slot holds which gallery image.

The panel can't report what's in its slots, so this map (kept in the state file under
`gallery_map`, keyed by slot number) is the only record. Gaps are fine: the panel plays the
explicit list of used slots, so removing one image never moves or re-uploads the others.
"""
from __future__ import annotations

from pixowl.render.gallery import GALLERY_MAX_SLOTS


class GalleryMap:
    def __init__(self, state: dict):
        self.state = state
        if "gallery_map" not in state:
            self._convert_old(state)

    @staticmethod
    def _convert_old(state: dict) -> None:
        """Older pixowl kept a list of hashes for slots 1..n (or just a count)."""
        hashes = list(state.pop("gallery_slots", None) or [])
        count = int(state.pop("gallery_count", 0) or 0) or len(hashes)
        sizes = state.get("gallery_sizes") or {}
        m = {}
        for slot in range(1, count + 1):
            h = hashes[slot - 1] if slot <= len(hashes) else None
            m[str(slot)] = {"hash": h, "name": None, "size": int(sizes.get(h, 0)) if h else 0}
        state["gallery_map"] = m
        state.pop("gallery_sig", None)
        state.pop("gallery_pin", None)

    @property
    def _m(self) -> dict:
        return self.state["gallery_map"]

    def slots(self) -> list[int]:
        return sorted(int(s) for s in self._m)

    def hash(self, slot: int) -> str | None:
        return (self._m.get(str(slot)) or {}).get("hash")

    def name(self, slot: int) -> str | None:
        return (self._m.get(str(slot)) or {}).get("name")

    def lib(self, slot: int) -> str | None:
        """The library item (pixowl.library) this slot holds, if the web app's picks put it there."""
        return (self._m.get(str(slot)) or {}).get("lib")

    def size(self, slot: int) -> int:
        return int((self._m.get(str(slot)) or {}).get("size") or 0)

    def listing(self) -> list[dict]:
        return [{"slot": s, "name": self._m[str(s)].get("name")} for s in self.slots()]

    def total_bytes(self) -> int:
        return sum(int(e.get("size") or 0) for e in self._m.values())

    def free_slots(self, n: int) -> list[int]:
        """Up to n free slots, lowest first (gaps left by removals are filled first)."""
        used = set(self.slots())
        return [s for s in range(1, GALLERY_MAX_SLOTS + 1) if s not in used][:n]

    def secs(self, slot: int) -> float | None:
        """How long the slot's GIF plays, if known."""
        return (self._m.get(str(slot)) or {}).get("secs")

    def put(self, slot: int, h: str, name: str | None, size: int, lib: str | None = None,
            secs: float | None = None) -> None:
        self._m[str(slot)] = {"hash": h, "name": name, "size": int(size)}
        if secs:
            self._m[str(slot)]["secs"] = round(float(secs), 2)
        if lib:
            self._m[str(slot)]["lib"] = lib

    def drop(self, slot: int) -> None:
        self._m.pop(str(slot), None)
