"""Regenerate the README logo images from the owl mascot: python scripts/make_logo.py"""
from pathlib import Path

from PIL import Image

from pixowl.render import owl

OUT = Path(__file__).resolve().parent.parent / "docs" / "img"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    frames, durs = owl.owl_frames()
    frames[0].resize((512, 512), Image.Resampling.NEAREST).save(OUT / "owl-front.png")
    big = [f.resize((256, 256), Image.Resampling.NEAREST) for f in frames]
    big[0].save(OUT / "owl-turn.gif", save_all=True, append_images=big[1:], duration=durs, loop=0)
    print(OUT)


if __name__ == "__main__":
    main()
